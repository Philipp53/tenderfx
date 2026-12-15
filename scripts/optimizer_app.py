"""optimizer_app.py - desktop GUI for the tender FX hedge optimizer (4000H).

A small end-user application built on scripts/optimizer.py + scripts/backtest.py.
It lets the user:
  * choose the optimisation wanted (policy, trade mode, solver, alpha,
    premium budget, gain threshold, date window),
  * run a walk-forward backtest over the demo tenders,
  * see a daily timeline of what happened (events, decisions, trades, PnL),
  * see results vs expected (realised PnL vs the CVaR the optimizer expected,
    and every policy vs the no-hedge baseline),
  * export the timeline and results tables to CSV.

Run with:  python scripts/optimizer_app.py
"""

import csv
import dataclasses
import json
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path

import numpy as np
import tkinter as tk
from tkinter import ttk, messagebox

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import backtest as bt           # noqa: E402
import company_data as cd       # noqa: E402
import optimizer as o           # noqa: E402
import montecarlo as mcm        # noqa: E402

APP_TITLE = "Tender FX Hedge Optimizer"
# Setup values (incl. the configurable contract margin) are remembered here.
SETTINGS_FILE = Path(__file__).resolve().parent / "optimizer_app_settings.json"
POLICY_LABELS = {
    "no_hedge": "No hedge (baseline)",
    "forward_full": "Forward, full amount (baseline)",
    "forward_expected": "Forward, expected amount (baseline)",
    "option_full": "Put option, full amount (baseline)",
    "rule_50": "Put option if p > 0.5 (baseline)",
    "optimiser": "CVaR optimizer (convex LP)",
}
SOLVER_LABELS = {"cuts": "Aggregated cuts (production)",
                 "lp": "Plain LP (verification)",
                 "cvxpy": "CVXPY (parity prototype)"}
MODE_LABELS = {"event_only": "Trade only on events",
               "event_trigger": "Events or big FX move",
               "daily": "Re-optimise every day"}


def _fmt(x, nd=2):
    if x is None:
        return ""
    return f"{x:,.{nd}f}"


def _fmtpct(x, nd=2):
    if x is None:
        return ""
    return f"{x * 100:.{nd}f}%"


class OptimizerApp(tk.Tk):
    """Main window: Setup / Timeline / Results / Help tabs."""

    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1180x760")
        self.option_add("*tearOff", False)
        self._cfg = o.Config()
        self._mkt = o.Market()
        self._results = {}      # policy -> (records, states, summary)
        self._company = None    # picked real company (vendor, bid_count)
        self._build_ui()
        self._load_settings()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self):
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        self._nb = nb
        nb.add(self._build_setup_tab(), text=" 1. Setup ")
        nb.add(self._build_timeline_tab(), text=" 2. Timeline ")
        nb.add(self._build_results_tab(), text=" 3. Results vs Expected ")
        nb.add(self._build_stats_tab(), text=" 4. Monte Carlo (FX paths) ")
        nb.add(self._build_help_tab(), text=" Help ")

    def _build_setup_tab(self):
        f = ttk.Frame(self._nb, padding=12)
        f.columnconfigure(1, weight=1)

        ttk.Label(f, text="Choose the optimisation wanted").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        # Policy
        ttk.Label(f, text="Policy").grid(row=1, column=0, sticky="w", pady=3)
        self.var_policy = tk.StringVar(value="compare_all")
        pols = ["compare_all"] + list(POLICY_LABELS.keys())
        ttk.Combobox(f, textvariable=self.var_policy, values=pols,
                     state="readonly", width=30).grid(row=1, column=1, sticky="w", pady=3)
        self.lbl_policy = ttk.Label(f, text="Run every policy and compare.",
                                    foreground="#555")
        self.lbl_policy.grid(row=1, column=2, sticky="w", padx=8)
        self.var_policy.trace_add("write", lambda *_: self.lbl_policy.configure(
            text="Run every policy and compare." if self.var_policy.get() == "compare_all"
            else POLICY_LABELS.get(self.var_policy.get(), "")))

        # Trade mode
        ttk.Label(f, text="Trade mode").grid(row=2, column=0, sticky="w", pady=3)
        self.var_mode = tk.StringVar(value="event_trigger")
        ttk.Combobox(f, textvariable=self.var_mode, values=list(MODE_LABELS),
                     state="readonly", width=30).grid(row=2, column=1, sticky="w", pady=3)
        self.lbl_mode = ttk.Label(f, text=MODE_LABELS["event_trigger"], foreground="#555")
        self.lbl_mode.grid(row=2, column=2, sticky="w", padx=8)
        self.var_mode.trace_add("write", lambda *_: self.lbl_mode.configure(
            text=MODE_LABELS.get(self.var_mode.get(), "")))

        # Solver
        ttk.Label(f, text="Solver").grid(row=3, column=0, sticky="w", pady=3)
        self.var_solver = tk.StringVar(value="cuts")
        ttk.Combobox(f, textvariable=self.var_solver, values=list(SOLVER_LABELS),
                     state="readonly", width=30).grid(row=3, column=1, sticky="w", pady=3)
        self.lbl_solver = ttk.Label(f, text=SOLVER_LABELS["cuts"], foreground="#555")
        self.lbl_solver.grid(row=3, column=2, sticky="w", padx=8)
        self.var_solver.trace_add("write", lambda *_: self.lbl_solver.configure(
            text=SOLVER_LABELS.get(self.var_solver.get(), "")))

        # Parameters
        params = [
            ("alpha (worst 1-alpha tail)", "alpha", "0.95"),
            ("premium budget (share of open volume)", "premium_budget_pct", "0.01"),
            ("gain threshold (share of open volume)", "gain_min_pct", "0.003"),
            ("big-move trigger (monthly sigmas)", "k_sigma", "1.0"),
            ("lot size (USD units)", "lot_size", "10000"),
            ("min trade (USD units)", "min_trade", "50000"),
            ("n FX scenarios per bucket", "n_fx", "500"),
            ("bid outcome enumeration cap (2^n)", "n_enum", "8"),
            ("contract margin if awarded (share, reporting)", "default_margin", "0.07"),
            ("implied-vol premium for option prices (vol pts)", "vol_premium", "0.01"),
        ]
        self._param_vars = {}
        r = 4
        for label, key, default in params:
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=2)
            v = tk.StringVar(value=default)
            ttk.Entry(f, textvariable=v, width=12).grid(row=r, column=1, sticky="w", pady=2)
            ttk.Label(f, text="(provisional - NOT FINAL)" if key in (
                "alpha", "premium_budget_pct", "gain_min_pct", "k_sigma",
                "lot_size", "min_trade", "n_fx", "n_enum", "default_margin") else "",
                foreground="#b00").grid(row=r, column=2, sticky="w", padx=8)
            self._param_vars[key] = v
            r += 1

        # Date window
        ttk.Label(f, text="Window start (YYYY-MM-DD)").grid(row=r, column=0, sticky="w", pady=2)
        self.var_start = tk.StringVar(value="2024-09-06")
        ttk.Entry(f, textvariable=self.var_start, width=12).grid(row=r, column=1, sticky="w", pady=2)
        r += 1
        ttk.Label(f, text="Window end (YYYY-MM-DD)").grid(row=r, column=0, sticky="w", pady=2)
        self.var_end = tk.StringVar(value="2026-09-30")
        ttk.Entry(f, textvariable=self.var_end, width=12).grid(row=r, column=1, sticky="w", pady=2)
        r += 1

        # Company data
        ttk.Separator(f, orient="horizontal").grid(row=r, column=0, columnspan=3,
                                                   sticky="we", pady=(10, 6))
        r += 1
        ttk.Label(f, text="Company data").grid(row=r, column=0, sticky="w", pady=2)
        r += 1

        ttk.Label(f, text="Data source").grid(row=r, column=0, sticky="w", pady=3)
        self.var_source = tk.StringVar(value="real")
        ttk.Combobox(f, textvariable=self.var_source, state="readonly", width=30,
                     values=["demo", "real"]).grid(row=r, column=1, sticky="w", pady=3)
        self.lbl_source = ttk.Label(
            f, text="Demo tenders (synthetic, 3 bids) / "
                    "Real companies from the extracted timeline.",
            foreground="#555")
        self.lbl_source.grid(row=r, column=2, sticky="w", padx=8)
        self.var_source.trace_add("write", self._on_source_change)
        r += 1

        ttk.Label(f, text="Min bids per company").grid(row=r, column=0, sticky="w", pady=3)
        self.var_min_bids = tk.StringVar(value="20")
        ttk.Entry(f, textvariable=self.var_min_bids, width=12).grid(
            row=r, column=1, sticky="w", pady=3)
        ttk.Label(f, text="(whole-process bid count for a fair comparison)",
                  foreground="#555").grid(row=r, column=2, sticky="w", padx=8)
        r += 1

        self.btn_pick = ttk.Button(f, text="Pick random company",
                                   command=self._pick_company)
        self.btn_pick.grid(row=r, column=1, sticky="w", pady=3)
        self.lbl_company = ttk.Label(f, text="No company picked yet.",
                                     foreground="#555")
        self.lbl_company.grid(row=r, column=2, sticky="w", padx=8)
        r += 1

        # Actions
        actions = ttk.Frame(f)
        actions.grid(row=r, column=0, columnspan=3, sticky="w", pady=(14, 0))
        self.btn_run = ttk.Button(actions, text="Run backtest",
                                  command=self._run_backtest)
        self.btn_run.pack(side="left")
        self.btn_export = ttk.Button(actions, text="Export CSV...",
                                     command=self._export_csv, state="disabled")
        self.btn_export.pack(side="left", padx=8)
        r += 1

        # Monte Carlo - same company / bids, N simulated EUR/USD paths
        simrow = ttk.LabelFrame(f, text=" Monte Carlo over simulated FX paths (presentation) ",
                                padding=8)
        simrow.grid(row=r, column=0, columnspan=3, sticky="we", pady=(10, 0))
        ttk.Label(simrow, text="FX paths").grid(row=0, column=0, sticky="w")
        self.var_nsims = tk.StringVar(value="1000")
        ttk.Entry(simrow, textvariable=self.var_nsims, width=7).grid(
            row=0, column=1, sticky="w", padx=(0, 12))
        ttk.Label(simrow, text="Optimiser scenarios per bucket").grid(
            row=0, column=2, sticky="w")
        self.var_sim_nfx = tk.StringVar(value="50")
        ttk.Entry(simrow, textvariable=self.var_sim_nfx, width=6).grid(
            row=0, column=3, sticky="w", padx=(0, 12))
        ttk.Label(simrow, text="CPU workers").grid(row=0, column=4, sticky="w")
        self.var_workers = tk.StringVar(value=str(max(1, (os.cpu_count() or 2) - 1)))
        ttk.Entry(simrow, textvariable=self.var_workers, width=4).grid(
            row=0, column=5, sticky="w", padx=(0, 12))
        ttk.Label(simrow, text="Path model").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.var_mc_model = tk.StringVar(value="gbm")
        ttk.Combobox(simrow, textvariable=self.var_mc_model, values=["gbm", "bootstrap"],
                     state="readonly", width=10).grid(row=1, column=1, sticky="w",
                                                      pady=(6, 0))
        ttk.Label(simrow, text="Drift").grid(row=1, column=2, sticky="w", pady=(6, 0))
        self.var_mc_drift = tk.StringVar(value="zero")
        ttk.Combobox(simrow, textvariable=self.var_mc_drift, values=["zero", "carry"],
                     state="readonly", width=8).grid(row=1, column=3, sticky="w",
                                                     pady=(6, 0))
        ttk.Label(simrow, text="Bid outcomes").grid(row=1, column=4, sticky="w",
                                                     pady=(6, 0))
        self.var_mc_outcomes = tk.StringVar(value="simulated")
        ttk.Combobox(simrow, textvariable=self.var_mc_outcomes,
                     values=["simulated", "real"], state="readonly",
                     width=10).grid(row=1, column=5, sticky="w", pady=(6, 0))
        self.btn_sims = ttk.Button(simrow, text="Run Monte Carlo",
                                   command=self._run_simulations)
        self.btn_sims.grid(row=1, column=6, sticky="w", padx=(12, 0), pady=(6, 0))
        ttk.Label(simrow, text="Keeps the company's real bids, simulates N EUR/USD paths "
                               "and runs every policy on each path. Outcomes 'simulated' "
                               "draws wins from the model's p (proof of concept); 'real' "
                               "uses actual awards (stress test). Results in tab 4.",
                  foreground="#555").grid(row=2, column=0, columnspan=7, sticky="w",
                                          pady=(6, 0))
        r += 1

        # Progress bar (makes a crash visible: the bar simply stops advancing)
        self.pb = ttk.Progressbar(f, maximum=1000, length=560)
        self.pb.grid(row=r, column=0, columnspan=3, sticky="we", pady=(10, 0))
        r += 1
        self.lbl_progress = ttk.Label(f, text="", foreground="#555")
        self.lbl_progress.grid(row=r, column=0, columnspan=3, sticky="w")
        r += 1

        self.status = ttk.Label(f, text="Ready. Choose settings and press Run.",
                                foreground="#444")
        self.status.grid(row=r, column=0, columnspan=3, sticky="w", pady=(10, 0))
        return f

    def _build_timeline_tab(self):
        f = ttk.Frame(self._nb, padding=8)
        cols = ("date", "events", "action", "reason", "pnl_total", "cvar_opt",
                "cvar_hold", "premium_used", "trades")
        self.tree = ttk.Treeview(f, columns=cols, show="headings")
        heads = {"date": "Date", "events": "Events (timeline)",
                 "action": "Action", "reason": "Reason",
                 "pnl_total": "PnL total (EUR)", "cvar_opt": "Expected CVaR opt",
                 "cvar_hold": "Expected CVaR hold", "premium_used": "Premium used",
                 "trades": "Trades placed"}
        widths = {"date": 90, "events": 220, "action": 60, "reason": 140,
                  "pnl_total": 110, "cvar_opt": 110, "cvar_hold": 110,
                  "premium_used": 90, "trades": 220}
        for c in cols:
            self.tree.heading(c, text=heads[c])
            self.tree.column(c, width=widths[c], anchor="w" if c in (
                "events", "reason", "trades") else "e")
        ys = ttk.Scrollbar(f, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")
        self.lbl_tl = ttk.Label(f, text="No run yet.", foreground="#555")
        self.lbl_tl.pack(side="bottom", anchor="w", pady=(4, 0))
        return f

    def _build_results_tab(self):
        f = ttk.Frame(self._nb, padding=8)
        # --- Scorecard: one-glance evaluation of the optimizer ---
        card = ttk.LabelFrame(f, text=" How did the optimizer perform? ", padding=10)
        card.pack(fill="x", pady=(0, 12))
        self._score_rows = [
            ("opt_pnl", "Optimizer final PnL"),
            ("nh_pnl", "No-hedge final PnL"),
            ("vs_nh", "Optimizer vs no-hedge"),
            ("rank", "Rank vs policies compared"),
            ("cvar_exp", "Expected CVaR at first trade"),
            ("realised", "Realised final PnL"),
            ("gap", "Realised vs expected"),
            ("cost", "Hedging cost (incl. premium)"),
            ("bids", "Bids won"),
            ("margin", "Contract margin (won bids)"),
            ("fx_eff", "FX effect on PnL (vs planned margin)"),
        ]
        self.sc = {}
        for i, (key, label) in enumerate(self._score_rows):
            ttk.Label(card, text=label).grid(row=i, column=0, sticky="w", pady=1)
            self.sc[key] = ttk.Label(card, text="-", foreground="#333")
            self.sc[key].grid(row=i, column=1, sticky="w", padx=(16, 0), pady=1)
        self.lbl_verdict = ttk.Label(
            card, text="Run a backtest to see how the optimizer did.",
            foreground="#333", font=("Segoe UI", 10, "bold"))
        self.lbl_verdict.grid(row=len(self._score_rows), column=0,
                              columnspan=2, sticky="w", pady=(8, 0))

        ttk.Label(f, text="Results vs expected - detail (summary per policy, "
                          "expected vs realised)").pack(anchor="w")
        cols = ("policy", "pnl_total", "cost", "premium", "trade_days",
                "n_bids", "bids_won", "vs_no_hedge")
        wrap1 = ttk.Frame(f)
        wrap1.pack(fill="x")
        self.tree_res = ttk.Treeview(wrap1, columns=cols, show="headings", height=8)
        for c, h in zip(cols, ("Policy", "Final PnL (EUR)", "Trading cost",
                               "Premium paid", "Trade days", "Bids", "Bids won",
                               "vs no-hedge")):
            self.tree_res.heading(c, text=h)
            self.tree_res.column(c, width=150 if c == "policy" else 110,
                                 anchor="w" if c == "policy" else "e")
        ys1 = ttk.Scrollbar(wrap1, orient="vertical", command=self.tree_res.yview)
        self.tree_res.configure(yscrollcommand=ys1.set)
        self.tree_res.pack(side="left", fill="x", expand=True)
        ys1.pack(side="right", fill="y")

        ttk.Label(f, text="Expected vs realised - the optimizer's tail forecast "
                          "vs the realised outcome", foreground="#333").pack(
            anchor="w", pady=(14, 2))
        cols2 = ("row", "expected", "realised", "gap", "note")
        self.tree_exp = ttk.Treeview(f, columns=cols2, show="headings", height=8)
        for c, h in zip(cols2, ("Comparison", "Expected (CVaR/forecast)",
                                "Realised", "Gap", "Note")):
            self.tree_exp.heading(c, text=h)
            self.tree_exp.column(c, width=260 if c in ("row", "note") else 140,
                                 anchor="w" if c in ("row", "note") else "e")
        self.tree_exp.pack(fill="both", expand=True)

        ttk.Label(f, text="Contract margin - assumed vs realised on won bids "
                          "(simplified: profit set at bid-date FX rate)",
                  foreground="#333").pack(anchor="w", pady=(14, 2))
        cols3 = ("bid", "contract", "assumed", "realised", "margin_pct", "fx")
        self.tree_margin = ttk.Treeview(f, columns=cols3, show="headings", height=6)
        for c, h in zip(cols3, ("Bid", "Contract value (EUR)", "Assumed margin (EUR)",
                                "Realised margin (EUR)", "Realised margin %",
                                "FX move bid->award")):
            self.tree_margin.heading(c, text=h)
            self.tree_margin.column(c, width=200 if c == "bid" else 130,
                                    anchor="w" if c == "bid" else "e")
        self.tree_margin.pack(fill="both", expand=True)
        self.lbl_res = ttk.Label(f, text="No run yet.", foreground="#555")
        self.lbl_res.pack(side="bottom", anchor="w", pady=(4, 0))
        return f

    def _build_stats_tab(self):
        """Monte Carlo results: per-policy statistics of the FX effect on PnL
        across N simulated EUR/USD paths, a verdict line and a histogram."""
        f = ttk.Frame(self._nb, padding=8)
        ttk.Label(f, text="FX effect on PnL across simulated EUR/USD paths "
                          "(FX effect = final PnL - margin planned at bid-date "
                          "rates; hedge effect = policy - no hedge on the same "
                          "path)", foreground="#333").pack(anchor="w")
        cols = ("policy", "fx_mean", "fx_std", "fx_p5", "fx_p95", "fx_cvar95",
                "hedge", "std_red", "beats", "premium", "tdays")
        heads = ("Policy", "Mean FX effect", "Std", "p5", "p95", "CVaR95 (worst 5%)",
                 "Hedge effect +-95% CI", "Std reduction", "Beats no hedge",
                 "Avg premium", "Trade days")
        self.tree_sims = ttk.Treeview(f, columns=cols, show="headings", height=7)
        for c, h in zip(cols, heads):
            self.tree_sims.heading(c, text=h)
            self.tree_sims.column(c, width=130 if c in ("policy", "hedge", "fx_cvar95")
                                  else 95, anchor="w" if c == "policy" else "e")
        self.tree_sims.pack(fill="x")
        self.lbl_stats_verdict = ttk.Label(f, text="", foreground="#333",
                                           font=("Segoe UI", 10, "bold"),
                                           wraplength=1100, justify="left")
        self.lbl_stats_verdict.pack(anchor="w", pady=(6, 0))
        self.lbl_stats = ttk.Label(f, text="No Monte Carlo run yet. Set the paths on "
                                           "the Setup tab and press 'Run Monte Carlo'.",
                                   foreground="#555")
        self.lbl_stats.pack(anchor="w", pady=(2, 4))
        self._hist_frame = ttk.Frame(f)
        self._hist_frame.pack(fill="both", expand=True)
        self._hist_canvas = None
        return f

    def _build_help_tab(self):
        f = ttk.Frame(self._nb, padding=10)
        txt = tk.Text(f, wrap="word", font=("Consolas", 10))
        txt.insert("1.0", HELP_TEXT)
        txt.configure(state="disabled")
        txt.pack(fill="both", expand=True)
        return f

    # ------------------------------------------------------------------
    # Backtest run
    # ------------------------------------------------------------------
    def _on_source_change(self, *_):
        """When the data source changes, set a sensible default window and
        reset the picked company."""
        self._company = None
        self.lbl_company.configure(text="No company picked yet.")
        if self.var_source.get() == "demo":
            self.var_start.set("2026-01-05")
            self.var_end.set("2026-07-03")
            self.lbl_source.configure(text="Demo tenders (synthetic, 3 bids)")
        else:
            self.var_start.set("2024-09-06")
            self.var_end.set("2026-09-30")
            self.lbl_source.configure(
                text="Real companies from the extracted timeline.")

    def _normalize_window(self, start, end):
        """Validate + snap the window to TARGET business days inside the FX data.

        Mirrors o.validate_window/o.normalize_window so the GUI fails with a
        clear message instead of crashing deep in the backtest loop, and so a
        window edge on a TARGET holiday does not silently drop bids (date audit
        2026-11-15). Returns (start', end') or raises ValueError."""
        if end < start:
            raise ValueError("end is before start")
        return o.normalize_window(start, end, self._mkt, label="window")

    def _pick_company(self):
        """Pick a random company with at least `min_bids` bids in the window."""
        try:
            min_bids = int(self.var_min_bids.get())
            start = date.fromisoformat(self.var_start.get())
            end = date.fromisoformat(self.var_end.get())
            if min_bids <= 0:
                raise ValueError("min bids must be >= 1")
            start, end = self._normalize_window(start, end)
        except ValueError as e:
            messagebox.showerror(APP_TITLE, f"Invalid min bids / window: {e}")
            return
        qual = cd.qualifying_companies(min_bids, start, end)
        if not qual:
            self._company = None
            self.lbl_company.configure(
                text=f"No company with >= {min_bids} bids in the window.")
            self.status.configure(
                text=f"No company with >= {min_bids} bids in the window.")
            return
        vendor, n = cd.pick_random_company(min_bids, start, end)
        self._company = (vendor, n)
        self.lbl_company.configure(
            text=f"{vendor} ({n} bids in window, >= {min_bids})")
        self.status.configure(
            text=f"Picked {vendor}: {n} bids in the window.")

    def _read_cfg(self):
        try:
            cfg = o.Config(
                alpha=float(self._param_vars["alpha"].get()),
                premium_budget_pct=float(self._param_vars["premium_budget_pct"].get()),
                gain_min_pct=float(self._param_vars["gain_min_pct"].get()),
                k_sigma=float(self._param_vars["k_sigma"].get()),
                lot_size=float(self._param_vars["lot_size"].get()),
                min_trade=float(self._param_vars["min_trade"].get()),
                n_fx=int(self._param_vars["n_fx"].get()),
                n_enum=int(self._param_vars["n_enum"].get()),
                default_margin=float(self._param_vars["default_margin"].get()),
                vol_premium=float(self._param_vars["vol_premium"].get()),
                trade_mode=self.var_mode.get(),
            )
            if not 0.0 <= cfg.default_margin < 1.0:
                raise ValueError("contract margin must be in [0, 1)")
            start = date.fromisoformat(self.var_start.get())
            end = date.fromisoformat(self.var_end.get())
            start, end = self._normalize_window(start, end)
            return cfg, start, end
        except ValueError as e:
            messagebox.showerror(APP_TITLE, f"Invalid settings: {e}")
            return None, None, None

    # ------------------------------------------------------------------
    # Settings persistence (the configured contract margin etc. survive
    # restarts: saved to SETTINGS_FILE on run / on exit, restored on start)
    # ------------------------------------------------------------------
    _PERSIST_ATTRS = ("var_policy", "var_mode", "var_solver", "var_start",
                      "var_end", "var_source", "var_min_bids", "var_nsims",
                      "var_sim_nfx", "var_workers", "var_mc_model",
                      "var_mc_drift", "var_mc_outcomes")

    def _collect_settings(self):
        """Gather every setup value that should be remembered across launches."""
        s = {key: v.get() for key, v in self._param_vars.items()}
        for attr in self._PERSIST_ATTRS:
            v = getattr(self, attr, None)
            if v is not None:
                s[attr] = v.get()
        return s

    def _save_settings(self):
        try:
            with open(SETTINGS_FILE, "w", encoding="utf-8") as fh:
                json.dump(self._collect_settings(), fh, indent=2)
        except Exception:
            pass   # non-fatal: the app still runs without persistence

    def _load_settings(self):
        if not SETTINGS_FILE.exists():
            return
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as fh:
                saved = json.load(fh)
        except Exception:
            return
        for key, val in saved.items():
            var = self._param_vars.get(key)
            if var is not None and isinstance(val, str):
                var.set(val)
                continue
            if key in self._PERSIST_ATTRS:
                attr = getattr(self, key, None)
                if attr is not None and isinstance(val, str):
                    try:
                        attr.set(val)
                    except Exception:
                        pass

    def destroy(self):
        """Save the current setup (incl. the contract margin) on exit."""
        self._save_settings()
        super().destroy()

    def _run_backtest(self):
        cfg, start, end = self._read_cfg()
        if cfg is None:
            return
        policy = self.var_policy.get()
        solver = self.var_solver.get()
        # Real-company mode: ensure a company is picked before running.
        if self.var_source.get() == "real" and self._company is None:
            self._pick_company()
            if self._company is None:
                return
        self.status.configure(text="Running backtest...")
        self.pb.configure(value=0)
        self.lbl_progress.configure(text="")
        self.update_idletasks()
        try:
            self._results, rows, exp_rows = self._compute(cfg, start, end,
                                                          policy, solver,
                                                          progress_cb=True)
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"Backtest failed:\n{e}")
            self.status.configure(text="Backtest failed.")
            return
        self.pb.configure(value=1000)
        self.lbl_progress.configure(text="Done.")
        self._fill_timeline(rows)
        self._fill_results(exp_rows)
        self._save_settings()
        self.btn_export.configure(state="normal")
        best = max(self._results.values(), key=lambda s: s[2]["pnl_total"])
        who = ""
        if self.var_source.get() == "real" and self._company:
            who = f" ({self._company[0]}, {self._company[1]} bids)"
        self.status.configure(
            text=f"Done{who}. Best policy by final PnL: {best[2]['policy']} "
                 f"({_fmt(best[2]['pnl_total'])} EUR). See tabs 2 and 3.")

    def _compute(self, cfg, start, end, policy, solver, progress_cb=None):
        """Run the requested policy (or every policy) and build view rows."""
        if self.var_source.get() == "real":
            vendor, _ = self._company
            mkt = self._mkt
            events, bids = cd.build_events(vendor, mkt, start, end, cfg)
            book0 = o.Book()
        else:
            cfg_demo, mkt, events, book0, ds, de = bt.demo_setup(cfg=cfg)
        results = {}
        policies = list(POLICY_LABELS) if policy == "compare_all" else [policy]
        for i, p in enumerate(policies):
            rec, st, summ = bt.run_simulation(p, book0, mkt, cfg, events,
                                              start, end, solver=solver,
                                              z_cache={}, u_cache={},
                                              progress_cb=(
                                                  self._progress(p, i, len(policies))
                                                  if progress_cb else None))
            results[p] = (rec, st, summ)
        tl_policy = policy if policy != "compare_all" else "optimiser"
        rows = self._timeline_rows(results[tl_policy])
        exp_rows = self._expected_rows(results)
        return results, rows, exp_rows

    # ------------------------------------------------------------------
    # Progress helper (makes a crash visible: the bar stops advancing)
    # ------------------------------------------------------------------
    def _progress(self, label, idx, n):
        """Return a progress_cb for run_simulation: advances the shared bar."""
        def cb(done, total, today):
            frac = (idx + done / max(total, 1)) / n
            self.pb.configure(value=int(frac * 1000))
            self.lbl_progress.configure(
                text=f"[{label}] {today} ({done}/{total} days)")
            self.update_idletasks()
        return cb

    # ------------------------------------------------------------------
    # Statistics batch (N simulations with different seeds)
    # ------------------------------------------------------------------
    def _run_simulations(self):
        """Monte Carlo: keep the company's bids/outcomes, simulate N EUR/USD
        paths (montecarlo.py) and run every policy on each path. Fills tab 4
        and writes paths.csv / summary.csv / pnl_hist.png."""
        cfg, start, end = self._read_cfg()
        if cfg is None:
            return
        try:
            n = int(self.var_nsims.get())
            sim_nfx = int(self.var_sim_nfx.get())
            workers = int(self.var_workers.get())
            if n <= 0 or sim_nfx <= 0 or workers <= 0:
                raise ValueError("paths, scenarios and workers must be >= 1")
        except ValueError as e:
            messagebox.showerror(APP_TITLE, f"Invalid Monte Carlo settings: {e}")
            return
        if self.var_source.get() == "real":
            if self._company is None:
                self._pick_company()
                if self._company is None:
                    return
            source, vendor = "real", self._company[0]
        else:
            source, vendor = "demo", "demo"
        cfg = dataclasses.replace(cfg, n_fx=sim_nfx)
        solver = self.var_solver.get()
        self.status.configure(text=f"Monte Carlo: {n} FX paths for {vendor} "
                                   f"on {workers} workers...")
        self.pb.configure(value=0)
        self.update_idletasks()
        t0 = time.time()

        def cb(done, total):
            el = time.time() - t0
            self.pb.configure(value=int(done / total * 1000))
            self.lbl_progress.configure(
                text=f"[Monte Carlo] {done}/{total} paths, {el:.0f}s elapsed, "
                     f"~{el / done * (total - done):.0f}s left")
            self.update()

        try:
            rows = mcm.run_mc(source, vendor, start, end, cfg, n,
                              policies=list(bt.POLICIES),
                              model=self.var_mc_model.get(),
                              drift=self.var_mc_drift.get(),
                              outcomes=self.var_mc_outcomes.get(),
                              workers=workers, solver=solver, progress_cb=cb)
            summ = mcm.summarize(rows, list(bt.POLICIES))
            outdir = ROOT / "output" / "montecarlo" / (
                f"{mcm.slug(vendor)}_{self.var_mc_outcomes.get()}_"
                f"{datetime.now():%Y%m%d_%H%M%S}")
            outdir, png = mcm.write_outputs(
                rows, summ, outdir, title=f"{vendor}: FX effect on PnL, {n} paths")
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"Monte Carlo failed:\n{e}")
            self.status.configure(text="Monte Carlo failed.")
            return
        self.pb.configure(value=1000)
        self._fill_sims(rows, summ, outdir)
        self._save_settings()
        self._nb.select(self._nb.index(self._nb.tabs()[3]))
        self.status.configure(
            text=f"Done: {n} FX paths for {vendor} in {time.time() - t0:.0f}s. "
                 f"See tab 4; files in {outdir}.")

    def _fill_sims(self, rows, summ, outdir=None):
        """Fill tab 4 from montecarlo.summarize() output."""
        self.tree_sims.delete(*self.tree_sims.get_children())
        for s in summ:
            nh = s["policy"] == "no_hedge"
            self.tree_sims.insert("", "end", values=(
                s["policy"], _fmt(s["fx_mean"]), _fmt(s["fx_std"]),
                _fmt(s["fx_p5"]), _fmt(s["fx_p95"]), _fmt(s["fx_cvar95"]),
                "" if nh else f"{_fmt(s['hedge_effect_mean'])} +- "
                              f"{_fmt(1.96 * s['hedge_effect_se'])}",
                "" if nh else f"{s['std_reduction_pct']:.0f}%",
                "" if nh else f"{s['share_beats_ref'] * 100:.0f}%",
                _fmt(s["premium_mean"]), f"{s['trade_days_mean']:.0f}"))
        v = mcm.verdict(summ)
        if mcm.LAST_ERRORS:
            v += (f"  ({len(mcm.LAST_ERRORS)} path(s) failed and were skipped: "
                  f"{mcm.LAST_ERRORS[0][1][:80]})")
        self.lbl_stats_verdict.configure(text=v)
        calib = rows[0].get("calib_vol") if rows else None
        self.lbl_stats.configure(
            text=f"{summ[0]['paths']} paths | outcomes {self.var_mc_outcomes.get()} | "
                 f"path model {self.var_mc_model.get()}, "
                 f"drift {self.var_mc_drift.get()}"
                 + (f", calibrated vol {calib * 100:.1f}% p.a." if calib else "")
                 + (f" | files: {outdir}" if outdir else ""))
        self._draw_hist(rows, [s["policy"] for s in summ])

    def _draw_hist(self, rows, policies):
        """Embed a histogram of the FX effect per policy (needs matplotlib)."""
        if self._hist_canvas is not None:
            self._hist_canvas.get_tk_widget().destroy()
            self._hist_canvas = None
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        except Exception:
            ttk.Label(self._hist_frame, text="(install matplotlib for the histogram)",
                      foreground="#555").pack(anchor="w")
            return
        fig = Figure(figsize=(9, 3.6), dpi=100)
        ax = fig.add_subplot(111)
        allfx = np.array([r["fx_effect"] for r in rows])
        bins = np.linspace(np.percentile(allfx, 0.5), np.percentile(allfx, 99.5), 50)
        for p in policies:
            ax.hist([r["fx_effect"] for r in rows if r["policy"] == p], bins=bins,
                    histtype="step", linewidth=1.5, label=p)
        ax.axvline(0, color="#888", linewidth=0.8)
        ax.set_xlabel("FX effect on PnL (EUR)")
        ax.set_ylabel("paths")
        ax.legend(fontsize=8)
        fig.tight_layout()
        self._hist_canvas = FigureCanvasTkAgg(fig, master=self._hist_frame)
        self._hist_canvas.draw()
        self._hist_canvas.get_tk_widget().pack(fill="both", expand=True)

    # ------------------------------------------------------------------
    # Timeline view
    # ------------------------------------------------------------------
    def _timeline_rows(self, result):
        rec, st, summ = result
        rows = []
        for r in rec:
            # 2026-11-16: presentation simplification - a plain hold because
            # of no event carries no information, so it is skipped. Rows with
            # events, trades or an interesting reason remain.
            if r["action"] == "hold" and r["events"] == 0 and not r["trades"]:
                continue
            trades = "; ".join(
                f"{t['instrument']} {t['side']} {t['notional_fc']:,.0f}"
                for t in r["trades"]) if r["trades"] else ""
            rows.append((r["date"], r["events_desc"] or "-", r["action"],
                         r["reason"], r["pnl_total"], r["cvar_opt"],
                         r["cvar_hold"], r["premium_used"], trades))
        return rows

    def _fill_timeline(self, rows):
        self.tree.delete(*self.tree.get_children())
        for r in rows:
            vals = (r[0], r[1], r[2], r[3],
                    _fmt(r[4]), _fmt(r[5]), _fmt(r[6]), _fmt(r[7]), r[8])
            self.tree.insert("", "end", values=vals)
        self.lbl_tl.configure(
            text=f"{len(rows)} days shown (no-event holds hidden) for "
                 f"{'all policies (timeline shows the CVaR optimizer)' if self.var_policy.get() == 'compare_all' else POLICY_LABELS[self.var_policy.get()]}"
                 + (f" | company: {self._company[0]}" if self.var_source.get() == "real"
                    and self._company else "") + ".")

    # ------------------------------------------------------------------
    # Scorecard view (simple evaluation of the optimizer)
    # ------------------------------------------------------------------
    def _fill_scorecard(self):
        """Fill the 'How did the optimizer perform?' panel.

        Rows: optimizer final PnL vs no-hedge, rank among the policies
        compared (higher PnL = better), expected CVaR at first trade vs
        realised final PnL, hedging cost and won bids. A one-line verdict
        summarises the result."""
        for key in self.sc:
            self.sc[key].configure(text="-", foreground="#333")
        if not self._results:
            self.lbl_verdict.configure(
                text="Run a backtest to see how the optimizer did.",
                foreground="#333")
            return
        opt = self._results.get("optimiser")
        if opt is None:
            self.lbl_verdict.configure(
                text="The CVaR optimizer was not part of this run - "
                     "select 'optimiser' or 'compare_all' on the Setup tab.",
                foreground="#b00")
            return
        rec, st, summ = opt
        nh = self._results.get("no_hedge")
        nh_sum = nh[2] if nh else None

        self.sc["opt_pnl"].configure(text=_fmt(summ["pnl_total"]) + " EUR")
        fx_txt = (f"{_fmt(summ.get('pnl_fx_effect', 0.0))} EUR "
                  f"(planned margin {_fmt(summ.get('pnl_planned', 0.0))} EUR")
        if nh_sum is not None and "pnl_fx_effect" in nh_sum:
            fx_txt += f"; no hedge {_fmt(nh_sum['pnl_fx_effect'])} EUR"
        self.sc["fx_eff"].configure(text=fx_txt + ")")
        if nh_sum is not None:
            self.sc["nh_pnl"].configure(text=_fmt(nh_sum["pnl_total"]) + " EUR")
            delta = summ["pnl_total"] - nh_sum["pnl_total"]
            better = delta >= 0
            self.sc["vs_nh"].configure(
                text=f"{_fmt(delta)} EUR "
                     f"({'hedging added value' if better else 'hedging cost money'})",
                foreground="#0a7d32" if better else "#b00")
        else:
            self.sc["nh_pnl"].configure(text="n/a (no no-hedge baseline)")
            self.sc["vs_nh"].configure(text="n/a (no no-hedge baseline)")

        # rank by final PnL, highest = best
        ranked = sorted(self._results.items(),
                        key=lambda kv: kv[1][2]["pnl_total"], reverse=True)
        pos = next((i for i, (p, _) in enumerate(ranked) if p == "optimiser"), None)
        if pos is not None:
            best_p, best_s = ranked[0]
            self.sc["rank"].configure(
                text=f"{pos + 1} of {len(ranked)}"
                     + ("" if pos == 0 else f" (best: {best_p} "
                       f"{_fmt(best_s[2]['pnl_total'])} EUR)"))
        else:
            self.sc["rank"].configure(text="n/a")

        # expected CVaR at the first optimisation vs realised final PnL
        opt_days = [r for r in rec if r["cvar_opt"] is not None]
        if opt_days:
            exp = opt_days[0]["cvar_opt"]
            real = summ["pnl_total"]
            gap = real - exp
            above = gap >= 0
            self.sc["cvar_exp"].configure(text=_fmt(exp) + " EUR")
            self.sc["realised"].configure(text=_fmt(real) + " EUR")
            self.sc["gap"].configure(
                text=f"{_fmt(gap)} EUR ("
                     + ("realised above the tail forecast" if above
                        else "realised below the tail forecast") + ")",
                foreground="#0a7d32" if above else "#b00")
        else:
            self.sc["cvar_exp"].configure(text="n/a")
            self.sc["realised"].configure(text=_fmt(summ["pnl_total"]) + " EUR")
            self.sc["gap"].configure(text="n/a")

        self.sc["cost"].configure(
            text=f"{_fmt(summ['trading_cost'])} EUR "
                 f"(premium {_fmt(summ['premium_paid'])} EUR)")
        self.sc["bids"].configure(
            text=f"{summ['bids_won']} of {summ['n_bids']}")

        # simplified contract margin: assumed at bid-date rate vs realised
        wm = summ.get("won_margins") or []
        if wm:
            assumed = summ.get("margin_assumed_pct", 0.0)
            realised = summ.get("margin_realized_pct")
            txt = (f"assumed {assumed:.1f}% -> realised {realised:.1f}% "
                   f"(FX {realised - assumed:+.1f} ppts)" if realised is not None
                   else f"assumed {assumed:.1f}% -> no won bids")
            self.sc["margin"].configure(
                text=txt,
                foreground="#0a7d32" if realised is not None and realised >= assumed
                else "#b00" if realised is not None else "#333")
        else:
            self.sc["margin"].configure(text="n/a (no won bids)")

        # one-line verdict
        bits = []
        if nh_sum is not None:
            delta = summ["pnl_total"] - nh_sum["pnl_total"]
            bits.append("Optimizer beat doing nothing by "
                        f"{_fmt(delta)} EUR" if delta >= 0 else
                        f"Hedging cost {_fmt(-delta)} EUR vs doing nothing")
        if pos is not None:
            bits.append(f"ranked {pos + 1} of {len(ranked)} by final PnL"
                        + (" (best)" if pos == 0 else ""))
        if opt_days:
            bits.append("realised PnL "
                        f"{'above' if summ['pnl_total'] >= opt_days[0]['cvar_opt'] else 'below'}"
                        " the expected worst-5% tail")
        self.lbl_verdict.configure(text="; ".join(bits) + "." if bits
                                   else "No comparison available.")
        fg = "#0a7d32" if (nh_sum is not None and summ["pnl_total"] >= nh_sum["pnl_total"]) \
            else "#333"
        self.lbl_verdict.configure(foreground=fg)

    # ------------------------------------------------------------------
    # Results vs expected view
    # ------------------------------------------------------------------
    def _expected_rows(self, results):
        rows = []
        for p, (rec, st, summ) in results.items():
            base = results.get("no_hedge", (None, None, None))[2]
            vs = None
            if base is not None and p != "no_hedge":
                vs = summ["pnl_total"] - base["pnl_total"]
            rows.append(("policy_summary", p, None, None, vs,
                         "negative = hedge costs more than no hedge"))
            # expected CVaR at first trade vs realised final PnL
            opt_days = [r for r in rec if r["cvar_opt"] is not None]
            if opt_days:
                exp = opt_days[0]["cvar_opt"]
                rows.append(("expected_cvar", p, exp, summ["pnl_total"],
                             summ["pnl_total"] - exp,
                             f"CVaR expected at first optimisation "
                             f"({opt_days[0]['date']}) vs final PnL"))
        return rows

    def _fill_results(self, exp_rows):
        # scorecard first (simple evaluation)
        self._fill_scorecard()
        # summary table
        self.tree_res.delete(*self.tree_res.get_children())
        no_hedge_pnl = None
        for p, (rec, st, summ) in self._results.items():
            if p == "no_hedge":
                no_hedge_pnl = summ["pnl_total"]
        for p, (rec, st, summ) in self._results.items():
            vs = "" if no_hedge_pnl is None or p == "no_hedge" else _fmt(
                summ["pnl_total"] - no_hedge_pnl)
            self.tree_res.insert("", "end", values=(
                p, _fmt(summ["pnl_total"]), _fmt(summ["trading_cost"]),
                _fmt(summ["premium_paid"]), summ["trade_days"],
                summ["n_bids"], summ["bids_won"], vs))
        # expected vs realised
        self.tree_exp.delete(*self.tree_exp.get_children())
        for r in exp_rows:
            kind, p, exp, real, gap, note = r
            if kind == "policy_summary":
                self.tree_exp.insert("", "end", values=(
                    f"{p}: PnL vs no-hedge",
                    "", "", _fmt(gap),
                    "negative = hedge costs more than no hedge"))
            else:
                self.tree_exp.insert("", "end", values=(
                    f"{p}: expected vs realised",
                    _fmt(exp), _fmt(real), _fmt(gap), note))
        # simplified contract margin table (policy-independent, use any run)
        self.tree_margin.delete(*self.tree_margin.get_children())
        for p, (rec, st, summ) in self._results.items():
            for m in (summ.get("won_margins") or []):
                self.tree_margin.insert("", "end", values=(
                    m["bid_id"], _fmt(m["contract_eur"]),
                    _fmt(m["assumed_margin"]), _fmt(m["realized_margin"]),
                    f"{m['margin_pct']:.2f}%", f"{m['fx_move'] * 100:.2f}%"))
            if summ.get("won_margins"):
                break   # margins identical across policies; show once
        self.lbl_res.configure(
            text=f"{len(self._results)} policy run(s). Best by final PnL: "
                 f"{max(self._results.values(), key=lambda s: s[2]['pnl_total'])[2]['policy']}.")

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------
    def _export_csv(self):
        if not self._results:
            return
        outdir = ROOT / "output" / "optimizer_app"
        outdir.mkdir(parents=True, exist_ok=True)
        p = self.var_policy.get()
        if p == "compare_all":
            p = "optimiser"
        if p in self._results:
            rec, st, summ = self._results[p]
            tl_path = outdir / f"timeline_{p}.csv"
            with open(tl_path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["date", "events", "action", "reason", "pnl_total",
                            "cvar_opt", "cvar_hold", "premium_used", "trades",
                            "margin_assumed_eur", "margin_realized_eur",
                            "margin_pct", "fx_move"])
                for r in rec:
                    if r["action"] == "hold" and r["events"] == 0 and not r["trades"]:
                        continue
                    w.writerow([r["date"], r["events_desc"], r["action"],
                                r["reason"], r["pnl_total"], r["cvar_opt"],
                                r["cvar_hold"], r["premium_used"],
                                "; ".join(f"{t['instrument']} {t['side']} "
                                          f"{t['notional_fc']:,.0f}"
                                          for t in r["trades"]),
                                r.get("margin_assumed_eur") or "",
                                r.get("margin_realized_eur") or "",
                                "" if r.get("margin_pct") is None
                                else f"{r['margin_pct']:.2f}%",
                                "" if r.get("fx_move") is None
                                else f"{r['fx_move'] * 100:.2f}%"])
        sum_path = outdir / "summary_all.csv"
        with open(sum_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["policy", "pnl_total", "trading_cost", "premium_paid",
                        "trade_days", "n_bids", "bids_won"])
            for p, (rec, st, summ) in self._results.items():
                w.writerow([p, summ["pnl_total"], summ["trading_cost"],
                            summ["premium_paid"], summ["trade_days"],
                            summ["n_bids"], summ["bids_won"]])
        messagebox.showinfo(APP_TITLE, f"Exported to:\n{tl_path}\n{sum_path}")


HELP_TEXT = """\
TENDER FX HEDGE OPTIMIZER - how to read this app
================================================

What the program does
---------------------
The company bids on TxDOT contracts priced in USD but books costs in EUR.
Between bid submission and award the EUR/USD rate can move, so a won contract
paid in USD can be worth less in EUR than expected. This app runs a walk-forward
backtest over the demo tenders: each day it applies the chosen policy and
records what happened.

Tab 1 - Setup
-------------
Choose the optimisation wanted:
  * Policy - the hedging strategy. The CVaR optimizer solves the convex LP from
    the 4000H lectures (Rockafellar-Uryasev form, see docs/optimizer_plan.md):
    it maximises the worst 5% (alpha=0.95) of the home-currency profit
    distribution by picking forwards and put options per award-date bucket.
    The other five entries are simple baselines used for comparison.
  * Trade mode - when the optimizer may trade: only on events (new bid, award,
    roll, revised probability), events or a large FX move, or every day.
  * Solver - aggregated cuts (fast, production), plain LP, or CVXPY.
  * Parameters are provisional (NOT FINAL) placeholders, adjustable here.
    'Contract margin if awarded (share)' sets the simplified margin
    assumption: the company books this profit share on a won contract,
    computed with the FX rate at the bid date (default 7%, heavy-highway
    net-margin benchmark). It is used for REPORTING only: the optimiser's
    risk measure is the FX P&L of each won bid against its bid-date rate
    (a lost bid contributes 0), so the margin no longer hides the FX risk.
    The results tab shows the FX effect = final PnL - planned margin.
  * Implied-vol premium - option prices use realised 60-day vol plus this
    add-on (default +1 vol point) as a proxy for implied vol; the FX
    scenarios themselves keep realised vol.
  * Premium budget - net premium paid over a rolling 365 days may not exceed
    budget share x probability-weighted open bid volume (no refill when a put
    expires).
  * Monte Carlo - keeps the chosen company's real bids, amounts, outcomes and
    award dates and simulates N EUR/USD paths (gbm: random walk with the vol
    of the 2 years before the window; bootstrap: resampled real daily
    returns). Drift 'zero' = no view; 'carry' = spot drifts like the forward
    (hedges then cost only their trading costs on average). Every policy runs
    on every path; tab 4 shows the statistics and a histogram.
    Bid outcomes: 'simulated' (default) draws won/lost per bid and path from
    the model's own win probability, so the probabilities are right by
    construction - the proof of concept. 'real' replays the actual awards -
    a stress test showing what a mis-calibrated win probability costs (e.g.
    a company that wins 13% of bids by count but only 2% by volume). Runtime ~5-7 s
    per path per CPU core for a 70-bid company (use fewer scenarios per bucket
    or event_only mode to go faster).
  * Progress bar below the buttons advances day by day during any long
    calculation. If the process crashes, the bar simply stops advancing,
    which makes it obvious where it failed.
  * Settings are remembered: every value on this tab (including the contract
    margin) is saved to scripts/optimizer_app_settings.json when a run
    finishes or the app closes, and restored the next time the app starts.
  * Company data - either the built-in demo tenders (3 synthetic bids) or a
    REAL company from the extracted timeline. In real mode:
      - Min bids per company: only companies that submitted at least this many
        bids inside the window are considered, so the policy comparison has a
        meaningful number of tenders (set, e.g., 20+ for a fair comparison).
      - Pick random company: picks one company uniformly at random among the
        qualifying ones and shows its bid count; press again for another pick.
      - If none is picked before Run, one is picked automatically.
    Award resolution on real data: WON -> won, LOST -> lost, REJECTED -> lost
    at letting; CENSORED/UNMATCHED rows have no award event, so those bids stay
    open, their hedges cash-settle at the bucket date and the bid is rolled
    (conservative treatment).
  * Window start/end - the backtest dates. The window is validated and snapped
    to TARGET business days that exist in the FX data (EUR/USD daily rates end
    2026-11-09); an out-of-range window is rejected with a clear message and a
    window edge on a TARGET holiday is shifted to the previous business day so
    no bid is silently dropped. For real companies the locked project window is
    2024-09-06 .. 2026-09-30.

Tab 2 - Timeline
----------------
One row per trading day (hold days with no events are hidden to keep the view
presentable): what events happened, whether the policy traded or held (and
why), the running PnL, and - for the optimizer - the expected CVaR it computed
that day (cvar_opt / cvar_hold) plus the premium used. On award days the
realised contract margin appears too (see tab 3).

Tab 3 - Results vs Expected
---------------------------
Top panel - "How did the optimizer perform?" (scorecard, one-glance answer):
  * Optimizer final PnL and no-hedge final PnL, with the difference: positive
    = hedging added value, negative = hedging cost money over this window.
  * Rank among the policies compared (higher final PnL = better, 1 of N).
  * Expected CVaR at the first optimisation vs the realised final PnL. The
    gap is normal: CVaR is a tail forecast, not a point forecast. Realised
    above expected means the worst 5% did not materialise.
  * Hedging cost (incl. premium paid) and bids won.
  * Contract margin: the assumed margin (e.g. 7% at the bid-date rate) vs
    the realized margin on the won bids; the difference is the FX effect.
Below - the detail tables:
  * Summary per policy: final PnL, trading cost, premium, trade days, bids and
    bids won, and the difference vs the no-hedge baseline (negative means the
    hedge cost more than doing nothing over this window).
  * Expected vs realised: for each policy, the CVaR it expected at the first
    optimisation vs the final realised PnL.
  * Contract margin per won bid: contract value in EUR, assumed margin (from
    the bid-date rate), realised margin, realised margin % and the FX move
    between bid and award - i.e. how the 7% assumption changed.

Tab 4 - Monte Carlo (FX paths)
------------------------------
Per policy over all paths: mean, std, p5/p95 and CVaR95 (mean of the worst 5%)
of the FX effect on PnL; the hedge effect (policy - no hedge on the same path)
with a 95% confidence interval; the std reduction vs no hedge; the share of
paths where the policy beats no hedge; average premium and trade days. A
verdict line summarises the optimiser, and a histogram shows the distributions.
Files: output/montecarlo/<company>_<time>/paths.csv, summary.csv, pnl_hist.png.

Why "optimizer == no_hedge / forward_full" can appear
-----------------------------------------------------
The LP only hedges when the hedge buys tail protection for less than it costs.
With the provisional 1% premium budget, a full put is too expensive per unit of
tail risk, so the LP may choose full forwards (like the forward_full baseline)
or no hedge at all (like the no_hedge baseline) when the FX tail is small. Both are genuine CVaR optima.
Raising the premium budget or volatility lets the LP pick options instead
(see tests T5/T5b).

Data
----
The app runs on the built-in demo tenders (3 synthetic bids, 2026) or on the
real extracted tenders (data/tender_timeline.csv): pick a real company with a
minimum number of bids for a meaningful comparison and the same walk-forward
backtest runs on that company's own bid stream. The backtest loop consumes a
generic event stream, so demo and real data share the exact same machinery.
"""


def main():
    app = OptimizerApp()
    app.mainloop()


if __name__ == "__main__":
    main()

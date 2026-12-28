import csv
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from controls import ReviewError, cents, decimal_text, read_csv, sha, write_csv
from generate_demo import create_demo
from reconstruction import (HEADERS, EXEC_HEADERS, NUMERIC, allocate, invariants, load_inputs, plan,
                            simulate, statements, line_net, trial_rows, roll_forward)


class ReconstructionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)
        self.data = create_demo(self.root / "data")

    def inputs(self):
        return load_inputs(self.data)

    def rewrite(self, key, transform, folder=None, headers=None):
        folder = folder or self.data
        headers = headers or HEADERS[key]
        p = folder / (key + ".csv")
        rows = read_csv(p, headers)
        transform(rows)
        write_csv(p, headers, rows, NUMERIC)
        return rows

    def cli(self, command, name, *, approved=True, observed=None, data=None, expected=0):
        data = data or self.data
        output = self.root / name
        args = [sys.executable, str(ROOT/"reconstruction.py"),command,"--data",str(data),"--out",str(output)]
        if approved:
            args += ["--decisions",str(data/"decisions.csv")]
        if observed:
            args += ["--observed",str(observed)]
        r = subprocess.run(args, text=True, capture_output=True)
        self.assertEqual(r.returncode, expected, r.stderr or r.stdout)
        return output

    def test_full_population_rollforward(self):
        inp = self.inputs()
        self.assertEqual(roll_forward(inp.opening,inp.ledger),inp.closing)
        self.assertEqual(set(inp.closing), {c for c,a in inp.chart.items() if a["postable"]=="YES"})
        self.assertEqual(sum(inp.closing.values()),0)

    def test_presets_differ_and_reconcile(self):
        signatures=[]
        for preset, profile, required_name in (
            ("SAAS","QBO","Deferred subscription revenue"),
            ("SERVICES","GENERIC","Project and implementation revenue"),
            ("GOODS","QBD","Inventory"),
        ):
            data = create_demo(self.root/preset,preset,profile)
            inp=load_inputs(data)
            names={a["name"] for a in inp.chart.values()}
            signatures.append(names)
            self.assertIn(required_name,names)
            review=plan(inp,data/"decisions.csv")
            observed, tb, execution=simulate(inp,review)
            self.assertEqual(tb,review["expected"])
            self.assertEqual(len(execution),3)
            self.assertEqual(sum(line_net(r) for r in observed),0)
        self.assertEqual(len({frozenset(n) for n in signatures}),3)

    def test_safe_routes_and_locked_holds(self):
        review=plan(self.inputs())
        actions={a["source_line"]["line_id"]:a for a in review["actions"]}
        self.assertEqual(actions["L01A"]["route"],"BULK")
        self.assertEqual(actions["L02A"]["route"],"JE")
        for sid in ("L04A","L05A","L06A","L07A","L10A"):
            self.assertEqual(actions[sid]["status"],"HOLD")
        self.assertIn("Locked",actions["L04A"]["hold_reason"])
        self.assertIn("UNMAPPED_LINE",{e["kind"] for e in review["exceptions"]})
        self.assertIn("OPENING_RESIDUAL",{e["kind"] for e in review["exceptions"]})

    def test_generic_requested_bulk_holds_not_silent_fallback(self):
        data=create_demo(self.root/"generic","SAAS","GENERIC")
        self.rewrite("mappings",lambda rows: rows[0].update(route="BULK"),folder=data)
        a=next(a for a in plan(load_inputs(data))["actions"] if a["source_line"]["line_id"]=="L01A")
        self.assertEqual(a["status"],"HOLD")

    def test_credit_reclass_and_split_exact_cents(self):
        inp=self.inputs(); review=plan(inp)
        for a in review["actions"]:
            v=line_net(a["source_line"])
            self.assertEqual(sum(m["net"] for m in a["allocations"]),v)
            self.assertTrue(all(m["net"]*v>=0 for m in a["allocations"]))
        split=next(a for a in review["actions"] if a["source_line"]["line_id"]=="L02A")
        self.assertEqual(len(split["allocations"]),2)
        group=[dict(weight_bp="5000",target="A"),dict(weight_bp="5000",target="B")]
        smallest_unit=1
        self.assertEqual(allocate(smallest_unit,group),[smallest_unit,0])
        self.assertEqual(allocate(-smallest_unit,group),[-smallest_unit,0])

    def test_approved_only_and_statement_invariants(self):
        inp=self.inputs();review=plan(inp,self.data/"decisions.csv")
        self.assertEqual(Counter(a["status"] for a in review["actions"]),{"APPROVED":3,"REJECTED":1,"PENDING":1,"HOLD":5})
        selected=[a for a in review["actions"] if a["status"]=="APPROVED"]
        shift=invariants(inp,review["expected"],selected)
        b=statements(inp,inp.closing);t=statements(inp,review["expected"])
        self.assertEqual(t["net_income"],b["net_income"])
        self.assertEqual(t["total_cost"],b["total_cost"])
        self.assertEqual(t["cogs"]-b["cogs"],shift)
        self.assertEqual(t["gross_profit"]-b["gross_profit"],-shift)
        self.assertEqual(t["opex"]-b["opex"],-shift)
        self.assertEqual(t["balance_sheet_control"],0)
        ledger,tb,evidence=simulate(inp,review)
        self.assertEqual(len(evidence),3)
        actual={r["line_id"]:r for r in ledger}
        self.assertEqual(actual["L01A"]["code"],"5100")
        for sid in ("L03A","L04A","L05A","L06A","L07A","L10A","L12A"):
            original=next(r for r in inp.ledger if r["line_id"]==sid)
            self.assertEqual(actual[sid],original)
        self.assertEqual(tb,review["expected"])

    def test_reject_duplicate_and_unbalanced_source(self):
        self.rewrite("gl",lambda rows:rows[1].update(line_id=rows[0]["line_id"]))
        with self.assertRaisesRegex(ReviewError,"duplicate source line"):
            self.inputs()

    def test_reject_unbalanced_journal(self):
        self.rewrite("gl",lambda rows:rows[0].update(debit=decimal_text(cents(rows[0]["debit"])+1)))
        with self.assertRaisesRegex(ReviewError,"unbalanced journal"):
            self.inputs()

    def test_balanced_but_wrong_closing_fails_by_account(self):
        def mutate(rows):
            rows[0]["net"]=decimal_text(cents(rows[0]["net"],signed=True)+1)
            rows[1]["net"]=decimal_text(cents(rows[1]["net"],signed=True)-1)
        self.rewrite("closing",mutate)
        with self.assertRaisesRegex(ReviewError,"does not tie to closing by account"):
            self.inputs()

    def test_missing_zero_balance_account_fails_full_population(self):
        self.rewrite("opening",lambda rows:rows.pop())
        with self.assertRaisesRegex(ReviewError,"full posting-account population"):
            self.inputs()

    def test_malformed_money_rejected(self):
        self.rewrite("gl",lambda rows:rows[0].update(debit=rows[0]["debit"]+"1"))
        with self.assertRaisesRegex(ReviewError,"invalid monetary"):
            self.inputs()

    def test_invalid_split_weights_and_duplicate_mapping(self):
        self.rewrite("mappings",lambda rows: rows[1].update(weight_bp="1"))
        with self.assertRaisesRegex(ReviewError,"split weights"):
            self.inputs()

    def test_duplicate_mapping_target_fails(self):
        self.rewrite("mappings",lambda rows: rows.append(dict(rows[0],mapping_id="NEW-ID")))
        with self.assertRaisesRegex(ReviewError,"duplicate target"):
            self.inputs()

    def test_cogs_shift_requires_explicit_intent(self):
        self.rewrite("mappings",lambda rows: rows[0].update(intent="SAME_GROUP"))
        with self.assertRaisesRegex(ReviewError,"COGS presentation"):
            self.inputs()

    def test_cross_statement_mapping_rejected(self):
        self.rewrite("mappings",lambda rows: rows[0].update(target="1200"))
        with self.assertRaisesRegex(ReviewError,"cross-statement"):
            self.inputs()

    def test_protected_target_holds(self):
        # Use protected chart restriction with same accounting group.
        self.rewrite("accounts",lambda rows: next(r for r in rows if r["code"]=="5100").update(restriction="TAX"))
        review=plan(self.inputs())
        action=next(a for a in review["actions"] if a["source_line"]["line_id"]=="L01A")
        self.assertEqual(action["status"],"HOLD")
        self.assertIn("Protected",action["hold_reason"])

    def test_hierarchy_cycle_fails(self):
        self.rewrite("accounts",lambda rows: next(r for r in rows if r["code"]=="1000").update(parent="1000"))
        with self.assertRaisesRegex(ReviewError,"cycle"):
            self.inputs()

    def test_stale_approval_fails_when_source_changed(self):
        self.rewrite("mappings",lambda rows: rows[0].update(reason="Changed mapping evidence"))
        with self.assertRaisesRegex(ReviewError,"stale fingerprint"):
            plan(self.inputs(),self.data/"decisions.csv")

    def test_held_action_cannot_be_approved(self):
        def change(rows):
            r=next(r for r in rows if r["action_id"]=="MOVE-L04A")
            r.update(decision="APPROVED",reviewer="Example",date="2026-10-02",note="Test")
        self.rewrite("decisions",change)
        with self.assertRaisesRegex(ReviewError,"held action"):
            plan(self.inputs(),self.data/"decisions.csv")

    def test_approval_requires_attribution(self):
        self.rewrite("decisions",lambda rows: next(r for r in rows if r["decision"]=="APPROVED").update(reviewer=""))
        with self.assertRaisesRegex(ReviewError,"reviewer"):
            plan(self.inputs(),self.data/"decisions.csv")

    def test_cli_full_workflow_approved_files_and_no_source_mutation(self):
        source_hashes={p.name:sha(p) for p in self.data.iterdir()}
        pending=self.cli("plan","initial",approved=False)
        plan_dir=self.cli("plan","reviewed")
        for filename in ("approved_je_preview.csv","approved_bulk_preview.csv"):
            with (pending/filename).open(newline="") as f:
                self.assertFalse(list(csv.DictReader(f)))
            with (plan_dir/filename).open(newline="") as f:
                rows=list(csv.DictReader(f))
            self.assertTrue(rows)
            self.assertTrue(all(r["status"]=="APPROVED" for r in rows))
        with (plan_dir/"account_bridge.csv").open(newline="") as f:
            bridge={r["code"]:r for r in csv.DictReader(f)}
        self.assertEqual(bridge["1100"]["retirement_status"],"OPEN_BALANCE")
        simulated=self.cli("simulate","simulated")
        reconciled=self.cli("reconcile","reconciled",observed=simulated)
        self.assertEqual(json.loads((reconciled/"summary.json").read_text())["result"],"PASS")
        self.assertEqual(source_hashes,{p.name:sha(p) for p in self.data.iterdir()})
        self.assertTrue((reconciled/"statement_reconciliation.csv").is_file())
        self.cli("simulate","simulated",expected=2)

    def test_observed_same_money_changed_line_detected(self):
        observed=self.cli("simulate","sim")
        self.rewrite("after_gl",lambda rows: rows[0].update(evidence_ref="WRONG-DOC"),
                     folder=observed,headers=HEADERS["gl"])
        out=self.cli("reconcile","failed",observed=observed,expected=1)
        rows=read_csv(out/"exception_audit.csv",["kind","reference","detail"])
        self.assertIn("GL_LINE_MISMATCH",{r["kind"] for r in rows})

    def test_observed_duplicate_execution_detected(self):
        observed=self.cli("simulate","sim")
        self.rewrite("execution",lambda rows:rows.append(dict(rows[0])),folder=observed,headers=EXEC_HEADERS)
        out=self.cli("reconcile","failed",observed=observed,expected=1)
        rows=read_csv(out/"exception_audit.csv",["kind","reference","detail"])
        self.assertIn("EXECUTION_MISMATCH",{r["kind"] for r in rows})

    def test_observed_chart_difference_detected(self):
        observed=self.cli("simulate","sim")
        self.rewrite("after_accounts",lambda rows:rows[0].update(name="Different heading"),
                     folder=observed,headers=HEADERS["accounts"])
        out=self.cli("reconcile","failed",observed=observed,expected=1)
        self.assertIn("CHART_MISMATCH",{r["kind"] for r in read_csv(out/"exception_audit.csv",["kind","reference","detail"])})

    def test_observed_balanced_wrong_account_detected(self):
        observed=self.cli("simulate","sim")
        rows=self.rewrite("after_gl",lambda rows:next(r for r in rows if r["line_id"]=="L01A").update(code="6200"),
                     folder=observed,headers=HEADERS["gl"])
        tb=roll_forward(self.inputs().opening,rows)
        write_csv(observed/"after_closing.csv",HEADERS["closing"],trial_rows(tb),NUMERIC)
        out=self.cli("reconcile","failed",observed=observed,expected=1)
        kinds={r["kind"] for r in read_csv(out/"exception_audit.csv",["kind","reference","detail"])}
        self.assertTrue({"GL_LINE_MISMATCH","ACCOUNT_TIE_OUT","STATEMENT_MISMATCH"}<=kinds)

    def test_bad_input_no_output(self):
        self.rewrite("mappings",lambda rows:rows[0].update(source="UNKNOWN"))
        out=self.cli("plan","not-created",approved=False,expected=2)
        self.assertFalse(out.exists())


if __name__=="__main__":
    unittest.main()

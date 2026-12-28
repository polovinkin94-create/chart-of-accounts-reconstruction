"""Chart-of-accounts reconstruction planner, simulation and reconciliation; local only."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

if __package__:
    from .controls import (ReviewError, cents, decimal_text, digest, new_directory, parse_date,
                          read_csv, require_id, require_text, sha, write_csv, write_json, yes_no)
else:
    from controls import (ReviewError, cents, decimal_text, digest, new_directory, parse_date,
                          read_csv, require_id, require_text, sha, write_csv, write_json, yes_no)

VERSION = "1.0.0"
TYPES = {"ASSET", "LIABILITY", "EQUITY", "REVENUE", "COGS", "OPEX"}
RESTRICTIONS = {"NONE", "BANK", "AR", "AP", "INVENTORY", "PAYROLL", "TAX", "FIXED_ASSET", "INTERCOMPANY"}
PROFILES = {"QBO", "QBD", "GENERIC"}
HEADERS = {
    "accounts": ["code", "name", "type", "parent", "postable", "phase", "retire", "restriction"],
    "opening": ["code", "net"],
    "closing": ["code", "net"],
    "gl": ["line_id", "journal_id", "date", "code", "classification", "debit", "credit", "transaction_type",
           "uses_items", "linked", "subledger", "payment_account", "evidence_ref"],
    "mappings": ["mapping_id", "source", "classification", "target", "weight_bp", "route", "intent", "reason"],
    "decisions": ["action_id", "fingerprint", "decision", "reviewer", "date", "note"],
}
BULK_TYPES = {"EXPENSE", "CHECK", "CREDIT_CARD_CHARGE"}
EXEC_HEADERS = ["action_id", "fingerprint", "route", "source_line_id", "result_journal_id"]
NUMERIC = {"net", "debit", "credit", "weight_bp", "opening_net", "source_activity_net", "before_net",
           "all_eligible_net", "approved_target_net", "observed_net", "difference", "all_eligible_delta",
           "approved_delta", "value", "target_net", "movement_net", "before", "after", "delta"}
STATEMENTS = ["assets", "liabilities", "equity_excluding_income", "revenue", "cogs", "opex",
              "total_cost", "gross_profit", "net_income", "balance_sheet_control"]
MOVEMENT_HEADERS = ["action_id", "fingerprint", "status", "route", "source_line_id", "source_journal_id",
                    "date", "evidence_ref", "source", "target", "mapping_id", "weight_bp", "intent",
                    "reason", "movement_net"]


@dataclass
class Inputs:
    config: dict
    chart: dict
    opening: dict
    closing: dict
    ledger: list
    mapping: dict
    basis: str


def read_config(path: Path) -> dict:
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReviewError(f"invalid config.json: {exc}") from exc
    if not isinstance(config, dict) or set(config) != {"start", "end", "locked_through", "profile", "preset"}:
        raise ReviewError("config requires start,end,locked_through,profile,preset")
    if not all(isinstance(v, str) for v in config.values()):
        raise ReviewError("config values must be strings")
    start, end = parse_date(config["start"], "start"), parse_date(config["end"], "end")
    if start > end:
        raise ReviewError("start must precede end")
    if config["locked_through"]:
        parse_date(config["locked_through"], "locked_through")
    if config["profile"] not in PROFILES:
        raise ReviewError("profile must be QBO, QBD or GENERIC")
    require_id(config["preset"], "preset")
    return config


def load_chart(rows: list) -> dict:
    chart = {}
    for r in rows:
        code = require_id(r["code"], "account code")
        if code in chart:
            raise ReviewError(f"duplicate account code {code}")
        require_text(r["name"], code)
        if r["type"] not in TYPES or r["phase"] not in {"EXISTING", "PROPOSED"} or r["restriction"] not in RESTRICTIONS:
            raise ReviewError(f"{code}: invalid type, phase or restriction")
        postable = yes_no(r["postable"], code)
        retiring = yes_no(r["retire"], code)
        if retiring and (r["phase"] != "EXISTING" or not postable or r["restriction"] != "NONE"):
            raise ReviewError(f"{code}: cannot retire protected, proposed or header account")
        chart[code] = dict(r)
    if not chart or not any(r["postable"] == "YES" for r in chart.values()):
        raise ReviewError("chart must contain posting accounts")
    for code, r in chart.items():
        parent = r["parent"]
        if parent:
            if parent not in chart:
                raise ReviewError(f"{code}: unknown parent")
            if chart[parent]["postable"] != "NO" or chart[parent]["type"] != r["type"]:
                raise ReviewError(f"{code}: parent must be nonposting and same statement type")
            if r["phase"] == "EXISTING" and chart[parent]["phase"] != "EXISTING":
                raise ReviewError(f"{code}: existing account under proposed parent")
        seen = {code}
        while parent:
            if parent in seen:
                raise ReviewError(f"{code}: hierarchy cycle")
            if parent not in chart:
                raise ReviewError(f"{code}: unknown ancestor")
            seen.add(parent)
            parent = chart[parent]["parent"]
    return chart


def load_trial(rows: list, chart: dict, label: str, before: bool = True) -> dict:
    leaves = {code for code, r in chart.items() if r["postable"] == "YES"}
    result = {}
    for r in rows:
        code = r["code"]
        if code not in leaves or code in result:
            raise ReviewError(f"{label}: unknown/nonposting/duplicate account {code}")
        net = cents(r["net"], signed=True)
        if before and chart[code]["phase"] == "PROPOSED" and net != 0:
            raise ReviewError(f"{label}: proposed account {code} has source balance")
        result[code] = net
    if result.keys() != leaves:
        raise ReviewError(f"{label}: full posting-account population required")
    if sum(result.values()) != 0:
        raise ReviewError(f"{label}: unbalanced trial balance")
    return result


def load_ledger(rows: list, chart: dict, config: dict, before: bool = True) -> list:
    seen, journal = set(), defaultdict(list)
    result = []
    for r in rows:
        sid = require_id(r["line_id"], "line ID")
        if sid in seen:
            raise ReviewError(f"duplicate source line {sid}")
        seen.add(sid)
        jid = require_id(r["journal_id"], "journal ID")
        if before and (sid.startswith("SIM-") or jid.startswith("SIM-")):
            raise ReviewError("reserved SIM- prefix in source ledger")
        if before and len(sid) > 60:
            raise ReviewError("source line identifier too long for deterministic simulation IDs")
        d = parse_date(r["date"], sid)
        if not parse_date(config["start"], "start") <= d <= parse_date(config["end"], "end"):
            raise ReviewError(f"{sid}: outside review period")
        code = r["code"]
        if code not in chart or chart[code]["postable"] != "YES" or (before and chart[code]["phase"] != "EXISTING"):
            raise ReviewError(f"{sid}: unknown/nonposting/proposed source account {code}")
        for key in ("classification", "transaction_type", "evidence_ref"):
            require_id(r[key], f"{sid} {key}")
        for key in ("uses_items", "linked", "payment_account"):
            yes_no(r[key], f"{sid} {key}")
        if r["subledger"] not in RESTRICTIONS:
            raise ReviewError(f"{sid}: unknown subledger classification")
        debit, credit = cents(r["debit"]), cents(r["credit"])
        if (debit > 0) == (credit > 0):
            raise ReviewError(f"{sid}: exactly one positive amount required")
        v = dict(r, debit=decimal_text(debit), credit=decimal_text(credit))
        journal[jid].append(v)
        result.append(v)
    for jid, group in journal.items():
        if len({(r["date"], r["transaction_type"]) for r in group}) != 1:
            raise ReviewError(f"{jid}: inconsistent journal date/type")
        if sum(line_net(r) for r in group) != 0:
            raise ReviewError(f"{jid}: unbalanced journal")
    return result


def line_net(r):
    return cents(r["debit"]) - cents(r["credit"])


def roll_forward(opening: dict, ledger: list) -> dict:
    result = dict(opening)
    for r in ledger:
        result[r["code"]] += line_net(r)
    return result


def load_mappings(rows, chart):
    groups, seen = defaultdict(list), set()
    for r in rows:
        mid = require_id(r["mapping_id"], "mapping ID")
        source, target = r["source"], r["target"]
        require_id(r["classification"], "classification")
        if mid in seen:
            raise ReviewError(f"duplicate mapping ID {mid}")
        seen.add(mid)
        if source == target or source not in chart or target not in chart:
            raise ReviewError(f"{mid}: unknown or identical source/target")
        a, b = chart[source], chart[target]
        if (a["postable"] != "YES" or b["postable"] != "YES" or a["phase"] != "EXISTING"
                or b["retire"] == "YES"):
            raise ReviewError(f"{mid}: invalid posting source/target or target marked for retirement")
        if a["type"] == b["type"]:
            if r["intent"] != "SAME_GROUP":
                raise ReviewError(f"{mid}: matching statement groups require SAME_GROUP")
        elif {a["type"], b["type"]} == {"COGS", "OPEX"}:
            if r["intent"] != "COGS_PRESENTATION":
                raise ReviewError(f"{mid}: COGS presentation change requires explicit intent")
        else:
            raise ReviewError(f"{mid}: cross-statement or financial group movement prohibited")
        if r["route"] not in {"AUTO", "JE", "BULK"}:
            raise ReviewError(f"{mid}: invalid route")
        require_text(r["reason"], mid)
        if not r["weight_bp"].isdigit() or len(r["weight_bp"]) > 5 or not 0 < int(r["weight_bp"]) <= 10000:
            raise ReviewError(f"{mid}: invalid allocation weight")
        groups[(source, r["classification"])].append(dict(r))
    for key, group in groups.items():
        if len({r["target"] for r in group}) != len(group) or len({r["route"] for r in group}) != 1:
            raise ReviewError(f"{key}: duplicate target or inconsistent route")
        if sum(int(r["weight_bp"]) for r in group) != 10000:
            raise ReviewError(f"{key}: split weights must total 10000 basis points")
        groups[key] = sorted(group, key=lambda r: r["target"])
    return groups


def load_inputs(folder: Path) -> Inputs:
    folder = Path(folder)
    keys = ("accounts", "opening", "closing", "gl", "mappings")
    paths = {k: folder / (k + ".csv") for k in keys} | {"config": folder / "config.json"}
    before_hash = {k: sha(v) for k, v in paths.items()}
    config = read_config(paths["config"])
    tables = {k: read_csv(paths[k], HEADERS[k]) for k in keys}
    if before_hash != {k: sha(v) for k, v in paths.items()}:
        raise ReviewError("input changed during read; rerun")
    chart = load_chart(tables["accounts"])
    opening = load_trial(tables["opening"], chart, "opening")
    closing = load_trial(tables["closing"], chart, "closing")
    ledger = load_ledger(tables["gl"], chart, config)
    actual = roll_forward(opening, ledger)
    if actual != closing:
        differences = ",".join(code for code in sorted(closing) if actual[code] != closing[code])
        raise ReviewError(f"opening + full GL does not tie to closing by account: {differences}")
    mapping = load_mappings(tables["mappings"], chart)
    return Inputs(config, chart, opening, closing, ledger, mapping, digest({"version": VERSION, "hashes": before_hash}))


def allocate(value: int, group: list) -> list[int]:
    # Largest remainder on absolute integer cents; restore source sign afterwards.
    products = [abs(value) * int(r["weight_bp"]) for r in group]
    parts = [n // 10000 for n in products]
    remainder = abs(value) - sum(parts)
    priority = sorted(range(len(group)), key=lambda i: (-(products[i] % 10000), group[i]["target"]))
    for i in priority[:remainder]:
        parts[i] += 1
    return [p if value >= 0 else -p for p in parts]


def route_action(r, group, inp, journal_flags):
    c, t = inp.chart[r["code"]], [inp.chart[m["target"]] for m in group]
    if inp.config["locked_through"] and r["date"] <= inp.config["locked_through"]:
        return "HOLD", "Locked source period"
    if c["restriction"] != "NONE" or any(a["restriction"] != "NONE" for a in t):
        return "HOLD", "Protected source or target account; owner/subledger review"
    if r["payment_account"] == "YES" or r["subledger"] != "NONE":
        return "HOLD", "Payment account or subledger flag; review source linkage"
    flags = journal_flags[r["journal_id"]]
    if flags["uses_items"] or flags["linked"] or flags["subledger"]:
        return "HOLD", "Item, linked or subledger journal; no automatic JE fallback"
    if r["transaction_type"] in {"PAYROLL", "INVENTORY", "INVOICE", "BILL", "SALES_RECEIPT", "RECEIVE_PAYMENT", "BILL_PAYMENT", "TAX"}:
        return "HOLD", "Transaction type outside conservative account-movement scope"
    if r["transaction_type"] not in BULK_TYPES | {"JOURNAL_ENTRY", "GENERAL"}:
        return "HOLD", "Unknown transaction type; confirm software and accounting constraints"
    requested = group[0]["route"]
    bulk = (inp.config["profile"] in {"QBO", "QBD"} and len(group) == 1
            and r["transaction_type"] in BULK_TYPES and not flags["ar_ap"])
    if requested == "BULK" and not bulk:
        return "HOLD", "Requested bulk route not eligible under conservative profile"
    route = "BULK" if requested == "BULK" or (requested == "AUTO" and bulk) else "JE"
    if route == "JE" and flags["ar_ap"]:
        return "HOLD", "AR/AP-linked journal; no automatic JE fallback"
    if route == "BULK" and flags["ar_ap"]:
        return "HOLD", "AR/AP-linked transaction"
    return route, ""


def plan(inp: Inputs, decisions: Path | None = None) -> dict:
    actions, exceptions = [], []
    flags = defaultdict(lambda: {"uses_items": False, "linked": False, "subledger": False, "ar_ap": False})
    for r in inp.ledger:
        f = flags[r["journal_id"]]
        f["uses_items"] |= r["uses_items"] == "YES"
        f["linked"] |= r["linked"] == "YES"
        f["subledger"] |= r["subledger"] != "NONE" or inp.chart[r["code"]]["restriction"] in {
            "INVENTORY", "PAYROLL", "TAX", "FIXED_ASSET", "INTERCOMPANY"}
        f["ar_ap"] |= inp.chart[r["code"]]["restriction"] in {"AR", "AP"}
    matched = Counter()
    for r in inp.ledger:
        group = inp.mapping.get((r["code"], r["classification"]))
        if not group:
            if inp.chart[r["code"]]["retire"] == "YES":
                exceptions.append({"kind": "UNMAPPED_LINE", "reference": r["line_id"],
                                   "detail": "Retiring account line has no matching rule"})
            continue
        route, reason = route_action(r, group, inp, flags)
        values = allocate(line_net(r), group)
        for m in group:
            matched[m["mapping_id"]] += 1
        a = {"action_id": "MOVE-" + r["line_id"], "route": route, "source_line": r,
             "allocations": [dict(m, net=v) for m, v in zip(group, values)], "hold_reason": reason,
             "basis_sha256": inp.basis}
        a["fingerprint"] = digest(a)
        a.update(status="HOLD" if route == "HOLD" else "PENDING", reviewer="", review_date="", review_note="")
        if reason:
            exceptions.append({"kind": "HELD_ACTION", "reference": a["action_id"], "detail": reason})
        actions.append(a)
    actions.sort(key=lambda a: a["action_id"])
    indexed = {a["action_id"]: a for a in actions}
    seen = set()
    if decisions:
        for r in read_csv(decisions, HEADERS["decisions"]):
            aid = r["action_id"]
            if aid in seen or aid not in indexed:
                raise ReviewError(f"duplicate or unknown review decision {aid}")
            seen.add(aid)
            a = indexed[aid]
            if a["fingerprint"] != r["fingerprint"]:
                raise ReviewError(f"stale fingerprint for {aid}")
            if not r["decision"]:
                if any(r[k] for k in ("reviewer", "date", "note")):
                    raise ReviewError(f"{aid}: incomplete decision")
                continue
            if a["status"] == "HOLD":
                raise ReviewError(f"{aid}: held action cannot be approved or rejected; resolve source issue")
            if r["decision"] not in {"APPROVED", "REJECTED"}:
                raise ReviewError(f"{aid}: invalid decision")
            require_text(r["reviewer"], "reviewer")
            require_text(r["note"], "review note")
            if parse_date(r["date"], "review date") < parse_date(a["source_line"]["date"], "source date"):
                raise ReviewError(f"{aid}: review date precedes transaction")
            a.update(status=r["decision"], reviewer=r["reviewer"], review_date=r["date"], review_note=r["note"])
    for key, rules in inp.mapping.items():
        for m in rules:
            if not matched[m["mapping_id"]]:
                exceptions.append({"kind": "UNUSED_MAPPING", "reference": m["mapping_id"], "detail": "No source lines matched"})
    for code, r in inp.chart.items():
        if r["retire"] == "YES" and inp.opening[code] != 0:
            exceptions.append({"kind": "OPENING_RESIDUAL", "reference": code,
                               "detail": "Opening balance stays intact; plan separately with verified opening migration"})
    approved = [a for a in actions if a["status"] == "APPROVED"]
    eligible = [a for a in actions if a["status"] != "HOLD"]

    def targets(selected):
        target = dict(inp.closing)
        for a in selected:
            r = a["source_line"]
            target[r["code"]] -= line_net(r)
            for m in a["allocations"]:
                target[m["target"]] += m["net"]
        return target

    expected, all_eligible = targets(approved), targets(eligible)
    for code, r in inp.chart.items():
        if r["retire"] == "YES" and expected[code] != 0:
            exceptions.append({"kind": "RETIREMENT_RESIDUAL", "reference": code,
                               "detail": "Approved target balance nonzero; do not inactivate"})
    # Explicit statement controls for every planned movement set.
    invariants(inp, expected, approved)
    invariants(inp, all_eligible, eligible)
    return {"actions": actions, "exceptions": exceptions, "expected": expected,
            "all_eligible": all_eligible, "matched": dict(matched)}


def statements(inp, balances):
    totals = Counter()
    for code, v in balances.items():
        totals[inp.chart[code]["type"]] += v
    a, liability, equity = totals["ASSET"], -totals["LIABILITY"], -totals["EQUITY"]
    revenue, cogs, opex = -totals["REVENUE"], totals["COGS"], totals["OPEX"]
    ni = revenue - cogs - opex
    return dict(zip(STATEMENTS, [a, liability, equity, revenue, cogs, opex, cogs + opex,
                                revenue - cogs, ni, a - liability - equity - ni]))


def invariants(inp, target, selected):
    before, after = statements(inp, inp.closing), statements(inp, target)
    for k in ("assets", "liabilities", "equity_excluding_income", "revenue", "total_cost", "net_income", "balance_sheet_control"):
        if before[k] != after[k]:
            raise ReviewError(f"statement control failed: {k}")
    cogs_change = 0
    for a in selected:
        source_type = inp.chart[a["source_line"]["code"]]["type"]
        for m in a["allocations"]:
            target_type = inp.chart[m["target"]]["type"]
            if source_type != target_type:
                if m["intent"] != "COGS_PRESENTATION":
                    raise ReviewError("undocumented COGS presentation shift")
                cogs_change += m["net"] if target_type == "COGS" else -m["net"]
    if (after["cogs"] - before["cogs"] != cogs_change or
        after["opex"] - before["opex"] != -cogs_change or
        after["gross_profit"] - before["gross_profit"] != -cogs_change):
        raise ReviewError("COGS/gross profit attribution failed")
    return cogs_change


def dr_cr(v):
    return dict(debit=decimal_text(max(v, 0)), credit=decimal_text(max(-v, 0)))


def je_lines(a):
    r = a["source_line"]
    # Source offset and exact signed target allocations; omit rounded zero target lines.
    journal = "SIM-" + a["action_id"]
    base = dict(r, journal_id=journal, transaction_type="JOURNAL_ENTRY", classification="RECONSTRUCTION",
                uses_items="NO", linked="NO", subledger="NONE", payment_account="NO")
    flows = [(r["code"], -line_net(r))] + [(m["target"], m["net"]) for m in a["allocations"] if m["net"]]
    return [dict(base, line_id=journal + "-" + str(i), code=code, **dr_cr(value))
            for i, (code, value) in enumerate(flows, 1)]


def simulate(inp, review):
    ledger = [dict(r) for r in inp.ledger]
    by_id = {r["line_id"]: r for r in ledger}
    execution = []
    for a in review["actions"]:
        if a["status"] != "APPROVED":
            continue
        r, aid = a["source_line"], a["action_id"]
        if a["route"] == "BULK":
            by_id[r["line_id"]]["code"] = a["allocations"][0]["target"]
            jid = r["journal_id"]
        else:
            rows = je_lines(a)
            ledger.extend(rows)
            jid = rows[0]["journal_id"]
        execution.append(dict(action_id=aid, fingerprint=a["fingerprint"], route=a["route"],
                              source_line_id=r["line_id"], result_journal_id=jid))
    checked = load_ledger(ledger, inp.chart, inp.config, before=False)
    actual = roll_forward(inp.opening, checked)
    if actual != review["expected"]:
        raise ReviewError("simulated full GL disagrees with independent approved targets")
    return checked, actual, execution


def trial_rows(values):
    return [{"code": code, "net": decimal_text(v)} for code, v in sorted(values.items())]


def write_plan(out, inp, review):
    actions, expected, eligible = review["actions"], review["expected"], review["all_eligible"]
    tracker, moves, je_queue, bulk_queue, decision_template = [], [], [], [], []
    track_headers = ["action_id", "fingerprint", "basis_sha256", "status", "route", "source_line_id",
                     "source_journal_id", "date", "source", "evidence_ref", "hold_reason",
                     "reviewer", "review_date", "review_note"]
    for a in actions:
        r = a["source_line"]
        base = dict(action_id=a["action_id"], fingerprint=a["fingerprint"], status=a["status"],
                    route=a["route"], source_line_id=r["line_id"], source_journal_id=r["journal_id"],
                    date=r["date"], evidence_ref=r["evidence_ref"], source=r["code"])
        tracker.append(base | {k: a[k] for k in ("basis_sha256", "hold_reason", "reviewer", "review_date", "review_note")})
        decision_template.append(dict(action_id=a["action_id"], fingerprint=a["fingerprint"], decision="", reviewer="", date="", note=""))
        for m in a["allocations"]:
            moves.append(base | {k: m[k] for k in ("target", "mapping_id", "weight_bp", "intent", "reason")}
                         | {"movement_net": decimal_text(m["net"])})
        if a["route"] == "JE":
            for l in je_lines(a):
                je_queue.append(base | l)
        elif a["route"] == "BULK":
            bulk_queue.append(base | dict(target=a["allocations"][0]["target"], movement_net=decimal_text(line_net(r)),
                                          transaction_type=r["transaction_type"], profile=inp.config["profile"]))
    bridge = []
    blocked_retire = {a["source_line"]["code"] for a in actions if a["status"] != "APPROVED"}
    mapped_source_ids = {a["source_line"]["line_id"] for a in actions}
    blocked_retire |= {r["code"] for r in inp.ledger if r["line_id"] not in mapped_source_ids}
    hierarchy = {code: [0, 0, 0] for code in inp.chart}
    for code, before in sorted(inp.closing.items()):
        a = inp.chart[code]
        bridge.append(dict(code=code, name=a["name"], type=a["type"], phase=a["phase"], retire=a["retire"],
                           opening_net=decimal_text(inp.opening[code]), source_activity_net=decimal_text(before-inp.opening[code]),
                           before_net=decimal_text(before), all_eligible_delta=decimal_text(eligible[code]-before),
                           all_eligible_net=decimal_text(eligible[code]), approved_delta=decimal_text(expected[code]-before),
                           approved_target_net=decimal_text(expected[code]),
                           retirement_status=("OPEN_BALANCE" if expected[code] else
                           ("BLOCKED_UNRESOLVED" if code in blocked_retire or inp.opening[code] != 0 else
                            "ZERO_BALANCE_REVIEW_REQUIRED")) if a["retire"] == "YES" else "NOT_REQUESTED"))
        parent = code
        while parent:
            for i, val in enumerate((before, eligible[code], expected[code])):
                hierarchy[parent][i] += val
            parent = inp.chart[parent]["parent"]
    hierarchy_rows = [dict(code=code, name=a["name"], type=a["type"], parent=a["parent"], postable=a["postable"],
                           phase=a["phase"], retire=a["retire"], restriction=a["restriction"],
                           before_net=decimal_text(hierarchy[code][0]), all_eligible_net=decimal_text(hierarchy[code][1]),
                           approved_target_net=decimal_text(hierarchy[code][2])) for code, a in sorted(inp.chart.items())]
    statement_rows = []
    for view_name, base, target in (("CLOSING_TB", inp.closing, expected),
            ("PERIOD_ACTIVITY", {c: v-inp.opening[c] for c,v in inp.closing.items()},
            {c:v-inp.opening[c] for c,v in expected.items()})):
        b, t = statements(inp, base), statements(inp, target)
        for key in STATEMENTS:
            statement_rows.append(dict(view=view_name, metric=key, before=decimal_text(b[key]), after=decimal_text(t[key]),
                                       delta=decimal_text(t[key]-b[key])))
    write_csv(out/"action_tracker.csv", track_headers, tracker)
    write_csv(out/"mapping_review.csv", MOVEMENT_HEADERS, moves, NUMERIC)
    je_headers = ["action_id","fingerprint","status","source_line_id","source_journal_id"] + HEADERS["gl"]
    bulk_headers = [k for k in MOVEMENT_HEADERS if k not in {"mapping_id","weight_bp","intent","reason"}] + ["transaction_type","profile"]
    write_csv(out/"je_review_queue.csv", je_headers, je_queue, NUMERIC)
    write_csv(out/"bulk_review_queue.csv", bulk_headers, bulk_queue, NUMERIC)
    write_csv(out/"approved_je_preview.csv", je_headers, [r for r in je_queue if r["status"]=="APPROVED"], NUMERIC)
    write_csv(out/"approved_bulk_preview.csv", bulk_headers, [r for r in bulk_queue if r["status"]=="APPROVED"], NUMERIC)
    write_csv(out/"decision_template.csv", HEADERS["decisions"], decision_template)
    write_csv(out/"account_bridge.csv", list(bridge[0]), bridge, NUMERIC)
    write_csv(out/"target_hierarchy.csv", list(hierarchy_rows[0]), hierarchy_rows, NUMERIC)
    write_csv(out/"chart_plan.csv", HEADERS["accounts"], [a for _,a in sorted(inp.chart.items())], NUMERIC)
    write_csv(out/"target_chart.csv", HEADERS["accounts"], target_chart(inp), NUMERIC)
    write_csv(out/"statement_bridge.csv", ["view","metric","before","after","delta"], statement_rows, NUMERIC)
    write_csv(out/"all_eligible_target.csv", HEADERS["closing"], trial_rows(eligible), NUMERIC)
    write_csv(out/"approved_target.csv", HEADERS["closing"], trial_rows(expected), NUMERIC)
    write_csv(out/"exception_audit.csv", ["kind","reference","detail"], review["exceptions"])
    write_json(out/"summary.json", {"mode":"PLAN_ONLY","profile":inp.config["profile"],"preset":inp.config["preset"],
        "basis_sha256":inp.basis,"source_tie_out":"PASS","statement_invariants":"PASS",
        "actions":dict(Counter(a["status"] for a in actions)), "routes":dict(Counter(a["route"] for a in actions)),
        "exception_count":len(review["exceptions"]),
        "approved_cogs_presentation_delta":decimal_text(invariants(inp, expected, [a for a in actions if a["status"]=="APPROVED"])),
        "retirement_ready":False})


def target_chart(inp):
    # Simulated creation only; retain every legacy account and all retirement requests.
    return [dict(a, phase="EXISTING") for _, a in sorted(inp.chart.items())]


def reconcile(inp, review, observed, out):
    expected_ledger, expected_tb, expected_exec = simulate(inp, review)
    errors = []
    observed_chart = list(load_chart(read_csv(observed/"after_accounts.csv", HEADERS["accounts"])).values())
    actual_ledger = load_ledger(read_csv(observed/"after_gl.csv", HEADERS["gl"]), inp.chart, inp.config, before=False)
    actual_tb = load_trial(read_csv(observed/"after_closing.csv", HEADERS["closing"]), inp.chart, "observed closing", before=False)
    actual_exec = read_csv(observed/"execution.csv", EXEC_HEADERS)
    gl_calc = roll_forward(inp.opening, actual_ledger)
    def compare_rows(expected, actual, key, kind):
        em, am = {}, {}
        for r in expected:
            em[r[key]] = r
        for r in actual:
            if r[key] in am:
                errors.append({"kind":kind,"reference":r[key],"detail":"Duplicate observed ID"})
            am[r[key]] = r
        for reference in sorted(set(em)|set(am)):
            if em.get(reference) != am.get(reference):
                errors.append({"kind":kind,"reference":reference,"detail":"Missing, extra or changed record versus approved preview"})
    compare_rows(target_chart(inp), observed_chart, "code", "CHART_MISMATCH")
    compare_rows(expected_ledger, actual_ledger, "line_id", "GL_LINE_MISMATCH")
    compare_rows(expected_exec, actual_exec, "action_id", "EXECUTION_MISMATCH")
    rows = []
    for code, expected in sorted(expected_tb.items()):
        rows.append(dict(code=code, expected_net=decimal_text(expected), observed_net=decimal_text(actual_tb[code]),
                         difference=decimal_text(actual_tb[code]-expected),
                         observed_rollforward=decimal_text(gl_calc[code]), result="PASS" if expected==actual_tb[code]==gl_calc[code] else "FAIL"))
        if expected != actual_tb[code] or gl_calc[code] != actual_tb[code]:
            errors.append({"kind":"ACCOUNT_TIE_OUT","reference":code,"detail":"Observed TB/GL differs from expected approved target"})
    expected_st, actual_st = statements(inp, expected_tb), statements(inp, actual_tb)
    statement_results = []
    source_st = statements(inp, inp.closing)
    for key in STATEMENTS:
        statement_results.append(dict(metric=key,before=decimal_text(source_st[key]),expected_net=decimal_text(expected_st[key]),
            observed_net=decimal_text(actual_st[key]),difference=decimal_text(actual_st[key]-expected_st[key]),
            result="PASS" if expected_st[key]==actual_st[key] else "FAIL"))
        if expected_st[key] != actual_st[key]:
            errors.append({"kind":"STATEMENT_MISMATCH","reference":key,"detail":"Observed statement differs from approved target"})
    write_csv(out/"account_reconciliation.csv", list(rows[0]), rows, NUMERIC | {"expected_net","observed_rollforward"})
    write_csv(out/"statement_reconciliation.csv", list(statement_results[0]), statement_results, NUMERIC | {"expected_net"})
    write_csv(out/"exception_audit.csv", ["kind","reference","detail"], errors)
    write_json(out/"summary.json", {"mode":"OBSERVED_RECONCILIATION","basis_sha256":inp.basis,
        "result":"FAIL" if errors else "PASS", "exception_count":len(errors),
        "scope":"Approved-actions-only, normalized observed export; unresolved plan items remain separate"})
    return not errors


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version",action="version",version="%(prog)s 1.0.0")
    subs=parser.add_subparsers(dest="command",required=True)
    for name in ("plan","simulate","reconcile"):
        p=subs.add_parser(name)
        p.add_argument("--data",required=True,type=Path)
        p.add_argument("--decisions",type=Path)
        p.add_argument("--out",required=True,type=Path)
        if name=="reconcile":
            p.add_argument("--observed",required=True,type=Path)
    args=parser.parse_args(argv)
    try:
        inp=load_inputs(args.data)
        review=plan(inp,args.decisions)
        result=True
        with new_directory(args.out) as out:
            if args.command=="plan":
                write_plan(out,inp,review)
            elif args.command=="simulate":
                ledger, tb, exec_rows=simulate(inp,review)
                write_csv(out/"after_accounts.csv",HEADERS["accounts"],target_chart(inp),NUMERIC)
                write_csv(out/"after_gl.csv",HEADERS["gl"],ledger,NUMERIC)
                write_csv(out/"after_closing.csv",HEADERS["closing"],trial_rows(tb),NUMERIC)
                write_csv(out/"execution.csv",EXEC_HEADERS,exec_rows)
                write_json(out/"summary.json",{"mode":"SIMULATION_ONLY","actions":len(exec_rows),"approved_target_tie_out":"PASS"})
            else:
                result=reconcile(inp,review,args.observed,out)
        if args.command=="plan":
            print("PLAN ONLY: source roll-forward and statement controls PASS; " +
                  " ".join(f"{status}={count}" for status,count in sorted(Counter(a["status"] for a in review["actions"]).items())))
        elif args.command=="simulate":
            print(f"SIMULATION ONLY: approved actions replayed; target tie-out PASS ({len(exec_rows)} actions)")
        else:
            print("OBSERVED RECONCILIATION:", "PASS" if result else "FAIL; inspect exception audit")
        return 0 if result else 1
    except (ReviewError,OSError) as exc:
        print(f"ERROR: {exc}",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())

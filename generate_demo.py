"""Generate local fictional chart, ledger, trial balances, mappings and review choices."""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

if __package__:
    from .controls import ReviewError, decimal_text, new_directory, write_csv, write_json
else:
    from controls import ReviewError, decimal_text, new_directory, write_csv, write_json
if __package__:
    from .reconstruction import HEADERS, NUMERIC, load_inputs, plan, trial_rows, roll_forward
else:
    from reconstruction import HEADERS, NUMERIC, load_inputs, plan, trial_rows, roll_forward

PRESETS = {
    "SAAS": ("Hosting", "Platform delivery costs", "Customer-facing software", "Subscription revenue"),
    "SERVICES": ("Delivery contractors", "Direct service labor", "Project tools", "Service revenue"),
    "GOODS": ("Fulfillment", "Direct goods fulfillment", "Shipping supplies", "Product revenue"),
}
PERIOD = "2026-09"


def create_demo(destination: Path, preset="SAAS", profile="QBO", seed=None):
    rng = random.SystemRandom() if seed is None else random.Random(seed)
    def invented():
        return rng.randrange(10**3,10**6)
    direct, direct_name, combined, revenue_name = PRESETS[preset]
    config = {"start":PERIOD+"-01","end":PERIOD+"-30","locked_through":PERIOD+"-05",
              "profile":profile,"preset":preset}
    def acc(code,name,typ,parent="",postable="YES",phase="EXISTING",retire="NO",restriction="NONE"):
        return dict(zip(HEADERS["accounts"], [code,name,typ,parent,postable,phase,retire,restriction]))
    chart = [
        acc("1000","Assets","ASSET",postable="NO"),
        acc("1010","Cash","ASSET","1000",restriction="BANK"),
        acc("1100","Legacy other current asset","ASSET","1000",retire="YES"),
        acc("1200","Other current asset","ASSET","1000",phase="PROPOSED"),
        acc("1300","Accounts receivable","ASSET","1000",restriction="AR"),
        acc("2000","Liabilities","LIABILITY",postable="NO"),
        acc("2100","Accounts payable","LIABILITY","2000",restriction="AP"),
        acc("3000","Equity","EQUITY",postable="NO"),
        acc("3100","Opening equity","EQUITY","3000"),
        acc("4000","Revenue","REVENUE",postable="NO"),
        acc("4100",revenue_name,"REVENUE","4000"),
        acc("5000","Cost of revenue","COGS",postable="NO",phase="PROPOSED"),
        acc("5100",direct_name,"COGS","5000",phase="PROPOSED"),
        acc("6000","Operating expenses","OPEX",postable="NO"),
        acc("6100","Legacy mixed overhead","OPEX","6000",retire="YES"),
        acc("6200","Administrative technology and operations","OPEX","6000",phase="PROPOSED"),
    ]
    # Presets are optional generic scaffold examples, not automatic accounting policies.
    scaffold = {
        "SAAS": [
            ("2200","Deferred subscription revenue","LIABILITY","2000","EXISTING","NONE"),
            ("4200","Usage-based service revenue","REVENUE","4000","PROPOSED","NONE"),
            ("5200","Customer support delivery","COGS","5000","PROPOSED","NONE"),
            ("5300","Platform delivery software","COGS","5000","PROPOSED","NONE"),
            ("6300","Research and development","OPEX","6000","PROPOSED","NONE"),
            ("6400","Sales and marketing","OPEX","6000","PROPOSED","NONE"),
            ("6500","General and administrative","OPEX","6000","PROPOSED","NONE"),
        ],
        "SERVICES": [
            ("1400","Unbilled project balances","ASSET","1000","EXISTING","AR"),
            ("2200","Customer project deposits","LIABILITY","2000","EXISTING","NONE"),
            ("4200","Project and implementation revenue","REVENUE","4000","PROPOSED","NONE"),
            ("5200","Direct project contractors","COGS","5000","PROPOSED","NONE"),
            ("5300","Job-specific tools and materials","COGS","5000","PROPOSED","NONE"),
            ("6300","Business development","OPEX","6000","PROPOSED","NONE"),
            ("6500","General and administrative","OPEX","6000","PROPOSED","NONE"),
        ],
        "GOODS": [
            ("1400","Inventory","ASSET","1000","EXISTING","INVENTORY"),
            ("1500","Inventory clearing","ASSET","1000","EXISTING","INVENTORY"),
            ("4200","Product shipping revenue","REVENUE","4000","PROPOSED","NONE"),
            ("5200","Product cost of sales","COGS","5000","PROPOSED","NONE"),
            ("5300","Inbound freight and landed cost","COGS","5000","PROPOSED","NONE"),
            ("5400","Fulfillment and packaging","COGS","5000","PROPOSED","NONE"),
            ("6400","Sales and marketing","OPEX","6000","PROPOSED","NONE"),
            ("6500","General and administrative","OPEX","6000","PROPOSED","NONE"),
        ],
    }
    chart += [acc(code,name,typ,parent,phase=phase,restriction=restriction)
              for code,name,typ,parent,phase,restriction in scaffold[preset]]
    opening={r["code"]:0 for r in chart if r["postable"]=="YES"}
    opening["1010"],opening["1100"]=invented(),invented()
    opening["3100"]=-sum(opening.values())
    ledger=[]
    def add(jid,day,first,second,kind,klass,*,credit_source=False,items=False,linked=False,subledger="NONE"):
        amount=invented()
        first_debit=0 if credit_source else amount
        first_credit=amount if credit_source else 0
        r=dict(journal_id=f"J{jid:02d}",date=PERIOD+f"-{day:02d}",transaction_type=kind,
            uses_items="YES" if items else "NO",linked="YES" if linked else "NO",subledger=subledger,evidence_ref=f"DOC-{jid:02d}")
        ledger.append(r|dict(line_id=f"L{jid:02d}A",code=first,classification=klass,debit=decimal_text(first_debit),
             credit=decimal_text(first_credit),payment_account="YES" if first=="1010" else "NO"))
        ledger.append(r|dict(line_id=f"L{jid:02d}B",code=second,classification="OTHER",debit=decimal_text(first_credit),
             credit=decimal_text(first_debit),payment_account="YES" if second=="1010" else "NO"))
    add(1,8,"6100","1010","EXPENSE","DIRECT")
    add(2,10,"6100","1010","GENERAL","MIXED")
    add(3,12,"6100","1010","GENERAL","REFUND",credit_source=True)
    add(4,3,"6100","1010","EXPENSE","DIRECT")
    add(5,15,"6100","1010","CHECK","DIRECT",items=True)
    add(6,16,"6100","1010","EXPENSE","DIRECT",linked=True)
    add(7,17,"6100","1010","PAYROLL","DIRECT",subledger="PAYROLL")
    add(8,18,"6100","1010","EXPENSE","UNKNOWN")
    add(9,19,"1100","1010","GENERAL","ASSET-TRANSFER")
    add(10,20,"6100","2100","BILL","DIRECT")
    add(11,21,"4100","1010","SALES_RECEIPT","OTHER",credit_source=True)
    add(12,22,"6100","1010","EXPENSE","DIRECT")
    def mapping(mid,source,classification,target,weight,route,intent,reason):
        return dict(zip(HEADERS["mappings"],[mid,source,classification,target,str(weight),route,intent,reason]))
    mappings=[
        mapping("RULE-01","6100","DIRECT","5100",10000,"AUTO","COGS_PRESENTATION",f"Separate {direct} from general overhead"),
        mapping("RULE-02","6100","MIXED","5100",6000,"JE","COGS_PRESENTATION",f"Allocate fictional {combined} to direct cost"),
        mapping("RULE-03","6100","MIXED","6200",4000,"JE","SAME_GROUP","Retain administrative portion as operating expense"),
        mapping("RULE-04","6100","REFUND","5100",10000,"JE","COGS_PRESENTATION","Review credit classification separately"),
        mapping("RULE-05","1100","ASSET-TRANSFER","1200",10000,"JE","SAME_GROUP","Move unrestricted asset activity into replacement account"),
    ]
    with new_directory(destination) as out:
        write_json(out/"config.json",config)
        for key,rows in {"accounts":chart,"opening":trial_rows(opening),
                         "closing":trial_rows(roll_forward(opening,ledger)),"gl":ledger,"mappings":mappings}.items():
            write_csv(out/(key+".csv"),HEADERS[key],rows,NUMERIC)
        review=plan(load_inputs(out))
        choices={"MOVE-L01A":"APPROVED","MOVE-L02A":"APPROVED","MOVE-L03A":"REJECTED","MOVE-L09A":"APPROVED"}
        decisions=[]
        for a in review["actions"]:
            status=choices.get(a["action_id"],"")
            decisions.append(dict(action_id=a["action_id"],fingerprint=a["fingerprint"],decision=status,
                reviewer="Synthetic Reviewer" if status else "",date="2026-10-02" if status else "",
                note="Fictional example only; no real approval" if status else ""))
        write_csv(out/"decisions.csv",HEADERS["decisions"],decisions)
    return destination


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--preset",choices=PRESETS,default="SAAS")
    p.add_argument("--profile",choices=("QBO","QBD","GENERIC"),default="QBO")
    p.add_argument("--seed")
    a=p.parse_args(argv)
    try:
        create_demo(a.out,a.preset,a.profile,a.seed)
    except (ReviewError,OSError) as exc:
        print(f"ERROR: {exc}",file=sys.stderr)
        return 2
    print("FICTIONAL INPUTS ONLY:",a.preset,a.profile)
    return 0

if __name__=="__main__":
    raise SystemExit(main())

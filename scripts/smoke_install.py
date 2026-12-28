"""Verify the installed distribution from a fresh working directory."""
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

def command(name, *args, cwd):
    suffix = ".exe" if os.name == "nt" else ""
    executable = Path(sysconfig.get_path("scripts")) / (name + suffix)
    return subprocess.run([str(executable), *map(str, args)], cwd=cwd, check=True, text=True, capture_output=True)

def main():
    with tempfile.TemporaryDirectory() as folder:
        work=Path(folder)
        assert "1.0.0" in command("coa-reconstruct","--version",cwd=work).stdout
        command("coa-demo","--help",cwd=work)
        for preset,profile in (("SAAS","QBO"),("GOODS","QBD"),("SERVICES","GENERIC")):
            data=work/(preset+"-data")
            decision=data/"decisions.csv"
            base=work/preset
            base.mkdir()
            command("coa-demo","--preset",preset,"--profile",profile,"--out",data,cwd=work)
            command("coa-reconstruct","plan","--data",data,"--out",base/"plan",cwd=work)
            command("coa-reconstruct","plan","--data",data,"--decisions",decision,"--out",base/"approved",cwd=work)
            command("coa-reconstruct","simulate","--data",data,"--decisions",decision,"--out",base/"simulation",cwd=work)
            result=command("coa-reconstruct","reconcile","--data",data,"--decisions",decision,"--observed",base/"simulation","--out",base/"reconciled",cwd=work)
            assert "OBSERVED RECONCILIATION: PASS" in result.stdout
            print(preset,profile,"installed workflow PASS")
if __name__=="__main__":
    main()

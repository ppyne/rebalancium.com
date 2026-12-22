import csv, subprocess, tempfile, pathlib, io, math
def run(path, *args):
    out=subprocess.check_output(["./rebalancium",str(path),*args],text=True)
    return {r["strategy"]:r for r in csv.DictReader(io.StringIO(out))}
def eq(a,b,tol=1e-5):
    assert math.isclose(float(a),b,rel_tol=0,abs_tol=tol),(a,b)
hist=run("data/btc_2025.csv")
eq(hist["periodic"]["final_usd"],982.042548)
eq(hist["band_2pp"]["final_usd"],984.262163)
eq(hist["band_2pp"]["trades"],6)
eq(hist["buy_hold"]["final_usd"],968.316276)
with tempfile.TemporaryDirectory() as d:
    p=pathlib.Path(d)/"input.csv"
    p.write_text("timestamp,price\n2025-01-01,100\n2025-01-02,120\n2025-01-03,100\n")
    v=run(p,"--fee-bps","0","--fixed-fee","0")
    eq(v["periodic"]["final_usd"],1008.333333)
    eq(v["buy_hold"]["final_usd"],1000)
    eq(v["periodic"]["trades"],2)
    v=run(p,"--fee-bps","0","--fixed-fee","0","--step","2")
    eq(v["periodic"]["trades"],0)
    p.write_text("timestamp,price\n2025-01-01T00:00:00Z,100\n2025-01-01T00:01:00Z,100\n")
    eq(run(p)["periodic"]["trades"],0)
    p.write_text("timestamp,price\n2025-01-01,100\n2025-01-01,120\n")
    assert subprocess.run(["./rebalancium",str(p)],capture_output=True).returncode==2
print("All tests passed")

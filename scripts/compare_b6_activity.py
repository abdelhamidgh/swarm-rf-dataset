"""Descriptive activity-mask comparison; matching IDs are not paired experiments."""
import argparse
import csv
from pathlib import Path
from statistics import mean, median


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--catalog",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    with a.catalog.open(encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    def key(r):
        name=Path(r["source_file"]).stem
        return r["drone_model"],name.rsplit("_",1)[1]
    clean={key(r):float(r["activity_fraction"]) for r in rows if r["condition"]=="clean"}
    if len(rows)!=48 or len(clean)!=12 or len({Path(r["source_file"]).stem for r in rows})!=48:
        raise ValueError("Unexpected catalog")
    results=[]
    for r in rows:
        value=float(r["activity_fraction"])
        baseline=clean[key(r)]
        if not 0<=value<=1:
            raise ValueError("Invalid activity fraction")
        results.append(dict(recording_id=Path(r["source_file"]).stem,drone_model=r["drone_model"],condition=r["condition"],activity_fraction=value,clean_same_id_fraction=baseline,difference=value-baseline))
    with a.out.open("x",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(results[0]));w.writeheader();w.writerows(results)
    for condition in ("clean","blue","wifi","both"):
        group=[r for r in results if r["condition"]==condition]
        values=[r["activity_fraction"] for r in group]
        print(condition,len(group),min(values),median(values),mean(values),max(values),"below clean:",sum(r["difference"]<0 for r in group))


if __name__=="__main__":
    main()

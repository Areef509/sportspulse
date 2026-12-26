import json, queries
rep={n:queries.run(n) for n in queries.Q if n!="search"}
open("validation_report.json","w",encoding="utf-8").write(json.dumps(rep,indent=1,default=str,ensure_ascii=False))
for n in ("overview","quality"): print(n, *rep[n], sep="\n")
for n in rep: print(n, len(rep[n]), rep[n][:2])

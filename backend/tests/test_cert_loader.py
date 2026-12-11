from app import pipeline
from app.cert_loader import load


def test_cert_r42_csvs_load_and_score(tmp_path):
    rows = ["id,date,user,pc,activity"]
    for d in range(1, 29):
        for u in range(1, 6):
            rows.append(f"{{L{d}-{u}}},01/{d:02d}/2010 08:0{u}:00,USR{u:04d},PC-{u},Logon")
            rows.append(f"{{O{d}-{u}}},01/{d:02d}/2010 17:0{u}:00,USR{u:04d},PC-{u},Logoff")
    (tmp_path / "logon.csv").write_text("\n".join(rows))
    (tmp_path / "email.csv").write_text(
        "id,date,user,pc,to,cc,bcc,from,size,attachments,content\n"
        "{E1},01/28/2010 23:10:00,USR0001,PC-9,x@gmail.com,,,USR0001@dtaa.com,5000000,2,hi\n")
    data = load(tmp_path)
    assert len(data.employees) == 5
    s = pipeline.run(data=data)
    assert len(s.days) > 100

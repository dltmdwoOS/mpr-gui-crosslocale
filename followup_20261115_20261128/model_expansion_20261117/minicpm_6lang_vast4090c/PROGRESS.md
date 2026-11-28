# PROGRESS (Arbeitsstand, 2026-11-17)

Erledigt:
- addon/ Baum (6lang-Module, MiniCPM-Variante run_rel_followup_6lang.py mit minicpmv, mc6/ Skripte: common_mc6.sh, run_rel6_mc.sh, run_expA6_mc.sh, run_consistency_mc.sh, env_check.py, check_rel6_gate.py, freeze_compare.py, consistency_*, contracts/, expA6_inputs/, models/, reference/)
- tools/consistency_select_minicpm.py; 600 ids == Qwen3-Teilmenge (gleich)
- build_addon.sh; upload/minicpm_6lang_addon_20261117.tar.gz sha dbf726db2f9165e5a91d22058959453ddbab1dc2e9dde17fd09b4ad9b53bef05 (neu bauen = sha aendert sich -> ADDON6_SHA in Queue nachziehen)
- upload/: minicpm_addon_20261115.tar.gz, sixbysix_addon_20261114.tar.gz, queue_6x6.sh (Kopien, sha geprueft)
- Messung: MiniCPM Visual-Tokens fr/ja Bilder 576..640 (732 lokale Dateien, 729 davon im Datensatz), 6x6 Bilder 576..640 (3644 Bilder) -> Gate-Bereich passt
- Median/Mittel frueher: REL 0.493/0.512 s, ExpA 0.489/0.504 s

Offen: queue_minicpm_6lang.sh, SHA256SUMS (upload), local_tests/, RUNBOOK_KO.md, Abschlussbericht.
Design: 6x6 wird ueber das unveraenderte queue_6x6.sh (MODELS=minicpm_v45) aufgerufen; setup_6x6 vorab via `queue_6x6.sh --fn fn_setup mc`.
- queue_minicpm_6lang.sh geschrieben (bash -n ok, --plan ok); ADDON6_SHA eingebettet. Offen: SHA256SUMS, Tests, RUNBOOK
- Tests: REL mock smoke+full ok (26057/29148, ids==InternVL35/Qwen3)
- Tests geschrieben (local_tests/run_queue_tests.sh), Fehler im package 00_final behoben; SHA256SUMS: upload/SHA256SUMS ohne Bilder-Tar, Top-Level mit. Offen: Testlauf wiederholen, RUNBOOK
- Tests 47/47 ok, mock_data_checks_result.txt geschrieben. Offen: RUNBOOK_KO.md, Bericht
- RUNBOOK_KO.md geschrieben. Nur noch Abschlussbericht.
## Review-Fixes (go-with-fixes) gestartet; v1-Kopien in superseded/
- Queue: Fixes 1,3,4,7,8 eingebaut (FORCE_SLOW_NET inner, smoke_6x6 nach model, Qwen-Delete vor Disk-Check, KEEP_MODEL_CACHE=1 default, pip-Fallback). Offen: 5 (SHA-Name), 2 (Integrationstest), Tests, RUNBOOK 6/9/10
- run_6x6_integration.sh geschrieben (echtes queue_6x6.sh, Q6_TEST=1), Lauf steht aus
- Punkt 9: 729 ist richtig (Bundle/Tar), 732 = lokale Ordner mit 3 ausgeschlossenen ja-Bildern; mock_data_checks_result.txt korrigiert. Integrationstest laeuft (2. Lauf)
- RUNBOOK Teil 1 editiert (SHA-Name, smoke_6x6, pip, 729). Offen: Stop-Prozedur, queue_6x6-Dateiliste, KEEP_MODEL_CACHE, Konsistenz-Hinweis, Testzahlen, QSHA
- Integrationstest 33/33; Queue sha cb5d22f3...; SHA-Dateien umbenannt. Lauf run_queue_tests.sh steht aus
- Review-Fixes fertig: queue sha cb5d22f3be234e4d..., Tests 55/55 + Integration 33/33, RUNBOOK aktualisiert

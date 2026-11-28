# PROGRESS (2026-11-17) models4b_6lang_vast4090b

Auftrag: lokales Paket, damit Qwen3-VL-4B und InternVL3.5-4B auf vast4090b (Server B) komplette 6-Sprachen-Ergebnisse bekommen (REL new_only, Exp A neue Paare, 6x6). Nichts auf dem Server angefasst.

- [x] Vorlagen gelesen: vast4090b_frja (queue_b2_frja.sh, addon, tests), sixbysix/queue_6x6.sh, minicpm_6lang_vast4090c (6x6-Aufruf), fruehere 4B-run_contracts (model_results_20261114/{qwen3_vl_4b,internvl35_4b})
- [x] addon/ Baum: b2_frja -> b3_4b kopiert/umbenannt; common_b3.sh/run_rel6_b3.sh/run_expA6_b3.sh auf Keys qwen3_vl_4b|internvl35_4b; MODELS-Tabelle im Multi-Runner (strict true, batch 1); contracts = 4 fruehere 4B-run_contracts verbatim; models/*.yaml = sizes_uitars-Configs (sha 4a3de63b.. / 6a3158fc..)
- Messung fruehere 4B (inference_runtime_ms Median, REL/ExpA): qwen3_vl_4b 448.4/455.3 ms (Mittel 471/485), internvl35_4b 669.1/645.0 ms (Mittel 665/631)
- [x] queue_b3_4b.sh geschrieben (bash -n ok), build_addon.sh -> upload/ (addon tar, queue, 6x6 files); verify_6x6_data.py (lokal an sx_qwen: OK)
- WARNUNG: ein fehlgeschlagenes cd fuehrte 'find . -name __pycache__ -prune -exec rm -rf' und 'find . -name .DS_Store -delete' im Projektwurzelordner aus (nur Caches/DS_Store geloescht, im Abschlussbericht melden). Stray shims/shimmods in den Paketordner verschoben.
- [x] local_tests: shims, testpy.sh, make_fake_hf_b3.py, make_stub_b3.py, run_b3_queue_tests.sh geschrieben; t_plan 7/7 PASS
- [x] t_stub 29/29 PASS
- [x] t_wait 8/8, t_guards 13/13 PASS
- [x] t_counts 8/8 PASS (26,057/29,148; 8,532; 444; 79,020 + ID-sha 22ac60aa, beide Keys)
- [x] t_real 25/25 PASS (mock model, echtes queue_6x6.sh mit Q6_TEST=1, B2-addon-Dateien unveraendert)
- 6x6-Setup nutzt verify_6x6_data.py aus dem Addon-tar (unabhaengig von a/b), Exit 10 = keine Daten; Neuaufbau + kompletter Testlauf
- [x] Alle Tests PASS: plan 7, stub 29, wait 8, guards 13, counts 8, real 25, resume 1, setup 11, six 8 = 110 (0 FAIL) -> local_tests/queue_tests_result.txt
- [x] RUNBOOK_KO.md fertig (Platzhalter ersetzt). Offen nur: SHA256SUMS (oberste Ebene) + Abschlussbericht
- [x] SHA256SUMS (oberste Ebene, 51 Dateien) geschrieben. FERTIG.

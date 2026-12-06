# Publication Manifest, Source Archive Identities & Privacy Sanitization Record

- **Repository Visibility:** Public (`ahmedkamel382/HandEye_ARVR_Tracker`)
- **Base Branch:** `first-full-working-demo` (`95ef3d55047fbf07ad37303b3080ef25a4380055`, Tree `29020b14a1a46b723daf676d3937d7ae8e9c4755`)
- **Review Branch:** `engineer4/offline-readiness-review`

## 1. Excluded Local-Only / Privacy-Sensitive Items (Not Uploaded to Public Repo)
- Raw per-run Python test logs (`logs/*.log`) containing local user-profile Python interpreter invocation lines (replaced by sanitized `TEST_RESULTS_SUMMARY.json`).
- Genuine user `%APPDATA%` / `%LOCALAPPDATA%`, Windows account credentials, tokens, private settings, webcam recordings, raw videos of identifiable people, compiled binaries, build trees, and model weights.
- Historical superseded ZIP archives (`Candidate01/02/03`, Stage B v1 ZIPs) and private teammate files — referenced by verified SHA-256 only.

## 2. Sanitized Publication Copies (Original Local Files Preserved Untouched)
- `benchmark_readiness_v2/NATIVE_INTEGRATION_RUNBOOK.md`:
  - Source SHA-256: `b8d9930e75236c27fd90f34c48c382587cfe9e1eeddd995516b4977cea050e12` -> Published SHA-256: `0b993891370354af91ba9c2eeb83d737c144402b25b8184c9126a94c10500c0f`
  - Reason: Removed local user-profile Python path and pointed offline example commands to published repo paths for public visibility.
  - Redaction summary: Replaced local base Python 3.11 user-profile path with `<BASE_PYTHON_311_EXE>`, and pointed offline example commands to repository-relative `evaluation/engineer4/offline_readiness/native_binding_unbound_candidate02/...` paths.
- `approval_requests/PRESERVED_LOCAL_APPROVALS_INDEX.md`:
  - Source SHA-256: `caac4eda46df6c5e10cd3519fbdfdc42b5adf96bb7c3138a350fa190a17f4842` -> Published SHA-256: `25bd0359a2431658606c3985989404a90134ebbcbe21c033b63c2707bc7f535a`
  - Reason: Removed personal coursework directory path for public repository privacy.
  - Redaction summary: Replaced local coursework file path for `E5_SUPERVISOR_REVIEW_02_RESPONSE.md` with `<LOCAL_ARCHIVED_E5_REVIEW_02_RESPONSE.md>`.

## 3. Authoritative Source Archive & Verification Document Hashes
- `E4_B4B_EXTERNAL_CANDIDATE_04.zip`: `42,751` B | SHA-256 `dee2a54e8c8bf2f75d961f96bcb1547fcaf4ff76d6d8f7dd97b57e08c1361772`
- `E4_NATIVE_BINDING_UNBOUND_CANDIDATE_02.zip`: `40,439` B | SHA-256 `824453c973abf446ec9b1a5125536639589a538c36c43dfb4285521a21b6c345`
- `E4_NATIVE_INTEGRATION_AND_BENCHMARK_READINESS_02.zip`: `15,592` B | SHA-256 `6f97dafd97f0a9af977e32c0d881caf679daedadc5a8fec7e26b37cbf3193b33`
- `E4_FAST_V2_PROSPECTIVE_PROTOCOL_AND_ANALYSIS_02.zip`: `12,866` B | SHA-256 `a8b00c1264f7dbbc956ca59b2d6c790ef5acb5afbd6c2293c4821580c5f2ff5f`
- `E4_TECHNICAL_REPORT_AND_EVIDENCE_02.zip`: `4,863` B | SHA-256 `41499ebc386330f03fc9a32bc0252ad41fd35b4da610d6d2ad7e41f99db26b54`
- `E4_COMPONENT_OWNER_APPROVAL_MATERIALS_02.zip`: `7,822` B | SHA-256 `9f510f4514cfad3de6c9cea844e9de815c206f97963646e464db55e20fdcc656`
- `E4_OFFLINE_ACCEPTANCE_CORRECTIONS_MASTER_SUPPLEMENT.md`: `7,380` B | SHA-256 `d92bcea8a66340ce26c68d71491a9d594c0d684cb2127b2e0fc56a25e9cbd08f`
- `BEFORE_AFTER_ACCEPTANCE_DEFECTS.md`: `9,235` B | SHA-256 `5e1a2297749050eac017b7f115e3250392c9a347b4bb3a9d73fdb15c8d7ff40a`
- `before_reproduction.json`: `1,005` B | SHA-256 `a39c39faabbc010ef52600d983b3534b09cddd984aff0f00ccf3dd03ead40eb5`

## 4. Complete Published File SHA-256 Inventory
| Published Path | Size (B) | Mode | SHA-256 |
|---|---:|---|---|
| `approval_requests/APPROVAL_REQUEST_AHMED_PROJECT_OWNER_V2.md` | `1881` | `byte_identical` | `141a2ff1f319f90ecbeb572cef231383bbe592b1349652d53c6a90d00273aa4c` |
| `approval_requests/APPROVAL_REQUEST_ENGINEER2_FAST_V2_PROTOCOL_V2.md` | `1760` | `byte_identical` | `00f2aefee733078a69019df123628a31bcf73e33be7ff79c638a11f29abcc5a6` |
| `approval_requests/APPROVAL_REQUEST_ENGINEER5_OS_SAFETY_V2.md` | `3451` | `byte_identical` | `8b3aa127a4f3c93d100d6baa2d9d79024d95524d9b668a578597accd40399774` |
| `approval_requests/APPROVAL_REQUEST_KARIM_E1_B4B_CANDIDATE04.md` | `1868` | `byte_identical` | `bc8ab1a51de84ea7baba79142005102a66795efd0b58d815471abafc785d8fcf` |
| `approval_requests/PRESERVED_LOCAL_APPROVALS_INDEX.md` | `3758` | `sanitized_publication_copy` | `25bd0359a2431658606c3985989404a90134ebbcbe21c033b63c2707bc7f535a` |
| `approval_requests/TEMPLATE_DUAL_INDIVIDUAL_RUN_AUTHORIZATION_R6_V2.md` | `1738` | `byte_identical` | `96d5afdfd43948280d4fea1fffc4585378fdf49ea0dfa53fa771a6fa47bc03eb` |
| `b4b_candidate04/CANDIDATE02_TO_04_TEST_MAPPING.md` | `5563` | `byte_identical` | `c1f841fca7ca88f12a10c17cb4b8b089ccb0b0ee21a2c1195d99fa94ca6e0b82` |
| `b4b_candidate04/e4_b4b_branch_composer_candidate04.py` | `29256` | `byte_identical` | `f4feb8899cc21a93c5f4c1116f889e9ba08eccb864242a3fe6af01d5d83837ac` |
| `b4b_candidate04/e4_b4b_chronology_validator_candidate04.py` | `53805` | `byte_identical` | `2eb152053da47e364af834b57f9cbe4b64761c8c05ca91d3a93d9a2764c73d79` |
| `b4b_candidate04/E4_PROPOSED_LIFECYCLE_CHRONOLOGY_ADDENDUM_V1_1_A1_CANDIDATE04.md` | `2971` | `byte_identical` | `fb77744892b13961f15777069adc6a42434056fc1d2bab955582d26834f4778a` |
| `b4b_candidate04/fixtures/r5_sched_f_wire.json` | `2176` | `byte_identical` | `342ec2a836c21c80a18d9f03cb2b259a89e3d2158ed98baa25c33d9d17ce9cba` |
| `b4b_candidate04/fixtures/rev4_b4b_ctrlbreak_wire.json` | `2121` | `byte_identical` | `a72ef3e31f7cbdab278c4e8eab2c915d11a19145b7444de70efd23f4a3e5b223` |
| `b4b_candidate04/test_e4_b4b_candidate04.py` | `50848` | `byte_identical` | `02705ecb46c7daec4bc03ce0b8673f55fff90035bedc7a797555501387927e31` |
| `benchmark_readiness_v2/benchmark_analyzer_v2.py` | `22188` | `byte_identical` | `6528bee922c1e589eb64c660f2ca23b17eeb8db9fadd473e575a58ebf7359a86` |
| `benchmark_readiness_v2/BENCHMARK_OPERATIONAL_SCOPE_NOTE.md` | `1741` | `generated_publication_doc` | `66e54a8ed9b8bccc94437d505648f60ed2980c2541d5e8bf0fa2902ad196e6f7` |
| `benchmark_readiness_v2/NATIVE_INTEGRATION_RUNBOOK.md` | `14034` | `sanitized_publication_copy` | `0b993891370354af91ba9c2eeb83d737c144402b25b8184c9126a94c10500c0f` |
| `benchmark_readiness_v2/PRELIMINARY_4_CELL_HAND_BENCHMARK_PLAN_V2.md` | `2485` | `byte_identical` | `7f603c0257bbc054b872764c53abcff5391cda67df6089ba80061e96a97d9290` |
| `benchmark_readiness_v2/test_benchmark_analyzer_v2.py` | `10902` | `byte_identical` | `d91501889f73f69ddb1af2b62321e5eaaf0dddb9f70452c87a8cedab83cf489b` |
| `fast_v2_prospective_protocol/physical_measurement_analyzer_v2.py` | `13953` | `byte_identical` | `3723e8d9635ee6bdd6786328a053abdc1c798ff5a2ca93843c5bfecdfe6ed0d2` |
| `fast_v2_prospective_protocol/PROSPECTIVE_FAST_HAND_V2_PROTOCOL_CANDIDATE_02.md` | `5577` | `byte_identical` | `38f35467a5612fc2c6f0e5216385ab23181ecba3c1de657db435a0c0a6b4a6dc` |
| `fast_v2_prospective_protocol/test_physical_measurement_analyzer_v2.py` | `6085` | `byte_identical` | `3a57d92532a189a47ec1c3370fba3db380b77140b66f376624fc9a2acbd0ea0f` |
| `native_binding_unbound_candidate02/binding_gates.py` | `22883` | `byte_identical` | `4590ef826f41a88cbebbde3266192583e9fcc122a78850dd85326cf4b5493461` |
| `native_binding_unbound_candidate02/custody_transaction.py` | `16925` | `byte_identical` | `9cb3fbd2eeb9f303511483c038381c180e2b5e7fc0326a9ef6fa39a532ee89eb` |
| `native_binding_unbound_candidate02/deadlines.py` | `1296` | `byte_identical` | `bfc88c7d3af38763274ccfe205b65df7f317e8037988d4dae739e97f59d33082` |
| `native_binding_unbound_candidate02/known_folders_design.py` | `2793` | `byte_identical` | `cb3910e2a7a206752751667f95e8491d04c8842aa8086e7801bc99265492da32` |
| `native_binding_unbound_candidate02/mock_child.py` | `2790` | `byte_identical` | `cea503007c2ea6197124f4ee3e89c3162de04811b05598f4438851cdaffcb86c` |
| `native_binding_unbound_candidate02/process_tree.py` | `10841` | `byte_identical` | `f3855f283504cbfae242327cdd6bc17895ecfa07993afcded703ed88a37592d7` |
| `native_binding_unbound_candidate02/Rehearse_Disposable.cmd` | `760` | `byte_identical` | `e215a146b0de916950561622c5a65efb933653345f9ac93d197849f29c2185ac` |
| `native_binding_unbound_candidate02/test_unbound_supervisor_02_integrated.py` | `15446` | `byte_identical` | `7d3667349e4932cba69c68dd475ea3b02dd1bfc539123845ad006e301a565705` |
| `native_binding_unbound_candidate02/UNBOUND_DESIGN_SPEC_02.md` | `2222` | `byte_identical` | `26b8550fa0895ec22f6d09211ff1c6698e7f33dad5d491105187a6a9cfcf8d92` |
| `native_binding_unbound_candidate02/unbound_supervisor.py` | `18529` | `byte_identical` | `866a06eb54d62cc4dae079a32b4ef836a31010477e89639af3604cd167bcec8c` |
| `native_binding_unbound_candidate02/win_primitives.py` | `11835` | `byte_identical` | `2266a6f45e1b2eceb96728c2aabe701a21216e8644ff33f615948600f823031f` |
| `README.md` | `7497` | `generated_publication_doc` | `5a48279b58d8bd633cb9a1968d3e529d0d8f63673d62781a57ae059920849341` |
| `technical_report/ENGINEER4_GRADUATION_TECHNICAL_REPORT_V2.md` | `9084` | `byte_identical` | `0b62e92545d7a3a0ba0bc8acef561a00cb8f4a73a9f7ffc9f3102a30c8a0552b` |
| `technical_report/figures/fig1_stationary_jitter_reduction.png` | `6429` | `byte_identical` | `c189e17dd23affed7ce6a5a21232f5e633ba7695cee6d76f678a719d12bc317b` |
| `technical_report/figures/fig1_stationary_jitter_reduction.svg` | `4328` | `byte_identical` | `dc4434ba188665cb24ff4d16ab54ff1dc8729496841934fc7f78cb61eaf2ab95` |
| `technical_report/figures/fig2_gaze_18_window_sd_raw_vs_filtered.png` | `10146` | `byte_identical` | `dc4853d9c3d73a124c44f1193a476b21e57e62e35d449b05ed6eb2d98a646784` |
| `technical_report/figures/fig2_gaze_18_window_sd_raw_vs_filtered.svg` | `8446` | `byte_identical` | `a5cb0357d1c08f9c80ec6099fd47cb1e457685df1bcac536f4fef8adb1c12a20` |
| `technical_report/figures/fig3_gaze_18_window_span_raw_vs_filtered.png` | `10541` | `byte_identical` | `30c76450d2f5e295d3ec8cd2f28ec96062f65a8b0a037ee3a19307078a0677c4` |
| `technical_report/figures/fig3_gaze_18_window_span_raw_vs_filtered.svg` | `8490` | `byte_identical` | `9c6ab347659686e2bbe5037adc056b51bb5d85536b1748f94b05ed3fad9efc35` |
| `technical_report/figures/fig4_supplementary_hand_lag_upper_bounds.png` | `6927` | `byte_identical` | `59cd969dc3e284375b61a2b4b1aa5575ee4569f48bce8eeae20768e559627bee` |
| `technical_report/figures/fig4_supplementary_hand_lag_upper_bounds.svg` | `4642` | `byte_identical` | `5baccf7bd369aee3ad5c3cbfc839d82fe16a9121a08c105a9728a807ce2b001d` |
| `technical_report/figures/fig5_rev5_synthetic_55s_cadence.png` | `8340` | `byte_identical` | `3c6d0e788a18ca6427994529113599a424dcbedb1aa41b80e35079a57be575e3` |
| `technical_report/figures/fig5_rev5_synthetic_55s_cadence.svg` | `17681` | `byte_identical` | `77ac24115273d570706be66edb5a664d01c5e0e129d8a1ee1dfcec5a102993d1` |
| `technical_report/generate_real_evidence_and_graphs.py` | `31630` | `byte_identical` | `62daf950e73ab15eba61f7b1ac21102bca03ca72382a8ca6c606c8657541c6fa` |
| `technical_report/recalculated_metrics_summary.json` | `5575` | `byte_identical` | `0f06d921f8ce53806e5ca243a21660efe503441e5f43d2f7f2c56393d691939d` |
| `technical_report/RESULTS_AND_LIMITATIONS_TABLE.md` | `3215` | `byte_identical` | `d8b1925e97dbd9c1e921ea9374d2ae05d5665e4fdb3369970bb87d000688f426` |
| `verification/BEFORE_AFTER_ACCEPTANCE_DEFECTS.md` | `9235` | `byte_identical` | `5e1a2297749050eac017b7f115e3250392c9a347b4bb3a9d95550b3ebf843df5` |
| `verification/before_reproduction.json` | `1005` | `byte_identical` | `a39c39faabbc010ef52600d983b3534b09cddd984aff0f00ccf3dd03ead40eb5` |
| `verification/E4_OFFLINE_ACCEPTANCE_CORRECTIONS_MASTER_SUPPLEMENT.md` | `7380` | `byte_identical` | `d92bcea8a66340ce26c68d71491a9d594c0d684cb2127b2e0fc56a25e9cbd08f` |
| `verification/TEST_RESULTS_SUMMARY.json` | `3982` | `generated_publication_doc` | `e40acb871ede4b3093611082f6569f1fcb37b7e593bca9f256b28936947af081` |

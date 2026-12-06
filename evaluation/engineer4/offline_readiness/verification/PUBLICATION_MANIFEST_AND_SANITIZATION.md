# Publication Manifest, Source Archive Identities & Privacy Sanitization Record

- **Repository Visibility:** Public (`ahmedkamel382/HandEye_ARVR_Tracker`)
- **Base Branch:** `first-full-working-demo` (`95ef3d55047fbf07ad37303b3080ef25a4380055`, Tree `29020b14a1a46b723daf676d3937d7ae8e9c4755`)
- **Review Branch:** `engineer4/offline-readiness-review` (Draft PR #18)
- **Total Published Files (including `.gitattributes` and this manifest):** `71`

## 1. Excluded Local-Only / Privacy-Sensitive Items (Intentionally Not Uploaded to Public Repo)
- Raw physical `E4REC v2` traces, `paired.csv`, `gaze.csv`, `blink.csv`, `console.log`, and `tray_snapshot.log` across historical sessions (`HandStationary01`, `GazeStationary02`, `HandAudio-slow-*`, `vertical-slow`, `Trials 1–9`, `H1`, `Exp 4/5/5b/6A/6B/7`, PR #16 Step 1/2/720p, Step 4B): large multi-MB session archives containing local host timestamps/paths; represented on GitHub via exact JSON summaries, figures, and session IDs.
- Compiled native executables (`core_engine.exe` Release `3E867D52…` & PR #16 `17218765…`), `vcpkg_installed`, `.venv`, and Treelite/MediaPipe binary artifacts: excluded from Git source control.
- Multi-MB synthesized `.wav` audio cue tracks: referenced by manifest and SHA-256 only.
- Raw per-run Python test logs (`logs/*.log`) containing local user-profile Python interpreter invocation lines: replaced by sanitized `verification/TEST_RESULTS_SUMMARY.json`.
- Genuine user `%APPDATA%` / `%LOCALAPPDATA%` transaction restoration receipts and `os_integration.ini` backups: private local profile data.
- Unchanged teammate-authored review and disposition files (`E5_SUPERVISOR_REVIEW_02_RESPONSE.md` `4332a3c7…`, `E5_PR17_REV4_AND_NATIVE_PLAN_RESPONSE.md` `152a49e7…`, `E3_720P_GAZE_INVESTIGATION_CLOSURE_DISPOSITION.md` `0244C9EB…`): not republished without explicit author permission; referenced by verified SHA-256.
- `e3_forensic_independent_reproduction.json` (`AA490CA4…`): retained locally because it records a local coursework path inside raw file-origin metadata; its complete verified forensic results (`14/14` hashes) are included in `historical_evidence/E4_PR16_FINAL_GAZE_INVESTIGATION_REPORT_v2.md`.
- Historical superseded ZIP archives (`Candidate01/02/03`, Stage B v1 ZIPs, `E5_WINDOWS_FAST_V2_SUPERVISOR_REVIEW_02.zip` `d2abea9b…`, frozen `E4_OFFLINE_TIMING_LAB_v0.2_CONTRACT_v1.1_20261203.zip` `032985c2…`, E2/E3 handover ZIPs): preserved locally byte-for-byte and referenced by SHA-256.

## 2. Sanitized Publication Copies (All Original Local Files Preserved Untouched)
- `benchmark_readiness_v2/NATIVE_INTEGRATION_RUNBOOK.md`:
  - Source SHA-256: `b8d9930e75236c27fd90f34c48c382587cfe9e1eeddd995516b4977cea050e12` -> Published SHA-256: `0b993891370354af91ba9c2eeb83d737c144402b25b8184c9126a94c10500c0f`
  - Redaction: Replaced local base Python 3.11 user-profile path with `<BASE_PYTHON_311_EXE>` and pointed offline example commands to repository-relative paths.
- `approval_requests/PRESERVED_LOCAL_APPROVALS_INDEX.md`:
  - Source SHA-256: `caac4eda46df6c5e10cd3519fbdfdc42b5adf96bb7c3138a350fa190a17f4842` -> Published SHA-256: `25bd0359a2431658606c3985989404a90134ebbcbe21c033b63c2707bc7f535a`
  - Redaction: Replaced local coursework directory path for `E5_SUPERVISOR_REVIEW_02_RESPONSE.md` with `<LOCAL_ARCHIVED_E5_REVIEW_02_RESPONSE.md>`.
- `historical_evidence/STEP4A_DSP_ON_OFF_COMPARISON_REPORT_v2.md`:
  - Source SHA-256: `241fd93263bc225231e4ed33f87e050273f341a8ca26f8a3d1c0958a8504e5b7` -> Published SHA-256: `3f7ffdbddc536434be33d88518bdcb4a1aa343053702d940a9df5171da5cad9e`
  - Redaction: Replaced local `file:///D:/GitHub/...` markdown links with repository-relative links (`./figures/...`, `./step4a_numerical_summary.json`) or local-archive filename citations; zero numerical or verdict changes.
- `historical_evidence/E4_STEP4_FINAL_EVIDENCE_HANDOVER.md`:
  - Source SHA-256: `40bf87af3fc1a9ee4ab1e66e6f56b22f937d11d12e4eaeea78ef6cc8856987a2` -> Published SHA-256: `ddde1703500b7864cd9d86be024be6b0851a81931898c0a73f6875a4905a5739`
  - Redaction: Replaced local user-profile `C:\Users\<user>\AppData\Local\...` paths with `%LOCALAPPDATA%\...` and local `D:\GitHub\...` directory prefixes with `<LOCAL_EVIDENCE_ROOT>` / `<LOCAL_PHYSICAL_ARCHIVE>`; preserved all transaction tags, receipt names, SHA-256s, metrics, and `PARTIALLY VERIFIED` limitations verbatim.
- `historical_evidence/SEGMENT_LEVEL_FAST_HAND_RESPONSIVENESS_ASSESSMENT.md`:
  - Source SHA-256: `680c2435c0be81d85715abf2924801c8d6817b8e63be481bfdd3b7c215ef774f` -> Published SHA-256: `2b8dc047bd7650c08e829798f3d7af86471f79371e468bab98f1d9d23511ef6b`
  - Redaction: Replaced local `file:///D:/GitHub/...` markdown links with repository-relative links (`./verifiers/score_fast_responsiveness.py`, `./segment_fast_responsiveness_analysis.json`) or local-archive citation; zero numerical or verdict changes.
- `historical_evidence/E4_PR16_FINAL_GAZE_INVESTIGATION_REPORT_v2.md`:
  - Source SHA-256: `94108df384902eb797a68388d905d6bdc478bbd6c57856f5febf8d11f7d43879` -> Published SHA-256: `84ee7fc7585a4e10f158cc7b3560c3f849e4bb40840ce5191162ae87997ef2d5`
  - Redaction: Replaced local `file:///D:/GitHub/...` links and local build/archive drive paths with repository-relative links (`./combined_18_window_statistics.json`) or non-sensitive archive placeholders; preserved all 18-window statistics, E3 forensic verification findings, and project-scope limitation verbatim.
- `historical_evidence/PR17_REV5_ENGINEER4_INDEPENDENT_REVIEW.md`:
  - Source SHA-256: `cdfa133ee6ea239e6d5687b2c1498d1ab906f95b6df6f831cec6722cdfbffb27` -> Published SHA-256: `319818e2bf808850685f8637cb6b95ab64196d8899dbc666f36e44279b2a6ebb`
  - Redaction: Replaced single local evidence directory path with `<LOCAL_EVIDENCE_ROOT>/E4_PR17_Rev5_Independent_Review_2026-12-06`; zero technical or verdict changes.

### LF-Normalized Verbatim Historical JSON Datasets (CRLF -> LF Only, Zero Content Changes)
- `historical_evidence/step4a_numerical_summary.json`: Source CRLF SHA-256 `90453b792e05f1ff3c3237a3abb3a547088ea91dd739c6827f07f1f5a201963b` -> Published LF SHA-256 `ab58b7565eccad3e7d6cfe945ab154004071fae7e8c51b1c87e98191fc19f531`
- `historical_evidence/segment_fast_responsiveness_analysis.json`: Source CRLF SHA-256 `83f46158a56de91a305c0e23f7443a2cbae627ac1c0519a3c5062143fe0a308e` -> Published LF SHA-256 `8c3961e1f52cf18a903eccc4e594171abad8ecdb71b82c1013a84686e4569307`
- `historical_evidence/combined_18_window_statistics.json`: Source CRLF SHA-256 `d94594286c692b6e166ce056db4f1157e94529308a277b1063c1e28be0edec17` -> Published LF SHA-256 `5770dfa58107ffde32b4e4677d6dfaccd2b9c142953b86913c1b30723bb2ff7c`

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
- `E4_TO_E2_FAST_HAND_RESPONSIVENESS_EVIDENCE_PACKAGE.zip`: `1,577,538` B | SHA-256 `b0acc57895314d3550a92ff45fc38022aef82458d0d562e02fd048efaa08041b`
- `E4_PR16_Final_Gaze_Investigation_Evidence_Package_v2_With_E3_Disposition.zip`: `2,692,386` B | SHA-256 `b176ee491525e50686cb5f4e7ffe8d32a21069a98dca147a2d7c261ee7400f22`
- `E5_WINDOWS_FAST_V2_SUPERVISOR_REVIEW_02.zip`: SHA-256 `d2abea9b437fb0f3aa47f8645276d23805232b6d9048f3e3b482707a6779964ef`
- `E4_OFFLINE_TIMING_LAB_v0.2_CONTRACT_v1.1_20261203.zip`: SHA-256 `032985c2559dc615e5159c7cc4d9a2232c19100a2bf14dd31c90f6794848292b`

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
| `ENGINEER4_COMPLETE_CONTRIBUTION_INDEX.md` | `74759` | `generated_publication_doc` | `5760c317db8748309efb43f61c67ac27c30b4e65d43ce385493aadb24ff347a4` |
| `fast_v2_prospective_protocol/physical_measurement_analyzer_v2.py` | `13953` | `byte_identical` | `3723e8d9635ee6bdd6786328a053abdc1c798ff5a2ca93843c5bfecdfe6ed0d2` |
| `fast_v2_prospective_protocol/PROSPECTIVE_FAST_HAND_V2_PROTOCOL_CANDIDATE_02.md` | `5577` | `byte_identical` | `38f35467a5612fc2c6f0e5216385ab23181ecba3c1de657db435a0c0a6b4a6dc` |
| `fast_v2_prospective_protocol/test_physical_measurement_analyzer_v2.py` | `6085` | `byte_identical` | `3a57d92532a189a47ec1c3370fba3db380b77140b66f376624fc9a2acbd0ea0f` |
| `historical_evidence/combined_18_window_statistics.json` | `34245` | `lf_normalized_json` | `5770dfa58107ffde32b4e4677d6dfaccd2b9c142953b86913c1b30723bb2ff7c` |
| `historical_evidence/E4_PR16_FINAL_GAZE_INVESTIGATION_REPORT_v2.md` | `25732` | `sanitized_publication_copy` | `84ee7fc7585a4e10f158cc7b3560c3f849e4bb40840ce5191162ae87997ef2d5` |
| `historical_evidence/E4_STEP4_FINAL_EVIDENCE_HANDOVER.md` | `14140` | `sanitized_publication_copy` | `ddde1703500b7864cd9d86be024be6b0851a81931898c0a73f6875a4905a5739` |
| `historical_evidence/figures/fig1_stationary_jitter_reduction_hand_gaze_v2.png` | `400940` | `byte_identical` | `19e8f40954492d563416105aa1e8b208aa02afe96dcf8803681b45954f950c6a` |
| `historical_evidence/figures/fig2_hand_responsiveness_raw_vs_filtered.png` | `315137` | `byte_identical` | `25cc8c9688a6d5b14c62015b1f2d7c57b73183261e693e316615999aeacea6ca` |
| `historical_evidence/figures/fig3_gaze_fixation_and_saccade_pr16.png` | `465975` | `byte_identical` | `045ba742d524deb76ee2cd5f0526b2f93a894375647f9a6b6e28ed815c887c30` |
| `historical_evidence/figures/fig4_tracking_loss_and_recovery_6a_6b.png` | `316139` | `byte_identical` | `74cdfc2662fe84ac869d793f421ca0d899fd38f2cc7379e67f0f6f448f821b02` |
| `historical_evidence/HISTORICAL_VERIFICATION_AND_SUPERVISOR_SUMMARY.md` | `11310` | `generated_publication_doc` | `09e01b81060b18d2c2023e28d31435e566b5ab427e1438820d3779baf36c89c8` |
| `historical_evidence/PR17_REV5_ENGINEER4_INDEPENDENT_REVIEW.md` | `25790` | `sanitized_publication_copy` | `319818e2bf808850685f8637cb6b95ab64196d8899dbc666f36e44279b2a6ebb` |
| `historical_evidence/segment_fast_responsiveness_analysis.json` | `100618` | `lf_normalized_json` | `8c3961e1f52cf18a903eccc4e594171abad8ecdb71b82c1013a84686e4569307` |
| `historical_evidence/SEGMENT_LEVEL_FAST_HAND_RESPONSIVENESS_ASSESSMENT.md` | `26188` | `sanitized_publication_copy` | `2b8dc047bd7650c08e829798f3d7af86471f79371e468bab98f1d9d23511ef6b` |
| `historical_evidence/STEP4A_DSP_ON_OFF_COMPARISON_REPORT_v2.md` | `15714` | `sanitized_publication_copy` | `3f7ffdbddc536434be33d88518bdcb4a1aa343053702d940a9df5171da5cad9e` |
| `historical_evidence/step4a_numerical_summary.json` | `21792` | `lf_normalized_json` | `ab58b7565eccad3e7d6cfe945ab154004071fae7e8c51b1c87e98191fc19f531` |
| `historical_evidence/verifiers/score_fast_responsiveness.py` | `21756` | `byte_identical` | `6080cbb865683ae0aca58cdf4a718e5ab58fcb8bb6164f827e76eb51c98bf273` |
| `historical_evidence/verifiers/verify_dual_channel_independence_pr16_v3.py` | `20628` | `byte_identical` | `caca931a95779ac11d903fa78e9b9cb1cebe3410d551f282181e9faf9449d236` |
| `historical_evidence/verifiers/verify_gaze_loss_recovery.py` | `24366` | `byte_identical` | `5c3a9658a4d2a68dea4964ff460620ca126ede2619c246e63b31a7ee6578f94e` |
| `historical_evidence/verifiers/verify_hand_loss_recovery.py` | `23198` | `byte_identical` | `77c8943127325c50ba80de4e80e42f91f1d313fe696a16c0110e5a15329f455a` |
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
| `README.md` | `8980` | `generated_publication_doc` | `1e9af3eab9eaac12bbb3e68c7c5c4aef5141db3f317e8252003b39605874595a` |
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

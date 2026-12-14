# Candidate02 -> Candidate03 -> Candidate04 Regression Coverage Mapping

This table maps every single one of Candidate02's **28** test functions (`test_e4_b4b_candidate02.py`) against Candidate03's 6 grouped functions and **Candidate04's restored 34-scenario test suite** (`test_e4_b4b_candidate04.py`), proving zero silent scenario loss and documenting every newly added acceptance-correction test.

| # | Original Candidate02 Test Function | Candidate03 Status | Candidate04 Restored Function |
|---|---|---|---|
| 1 | `test_01_qualifying_duration_elapsed` | Grouped in `test_j1_campaign_attestation...` | `test_01_qualifying_duration_elapsed_complete_vs_empty_vs_partial_attestation` |
| 2 | `test_02_duration_elapsed_with_strictly_post_commit_late_signal` | Omitted in C03 grouping -> **RESTORED** | `test_02_duration_elapsed_with_strictly_post_commit_late_signal` |
| 3 | `test_03_main_owned_source_lost_exit_3` | Omitted in C03 grouping -> **RESTORED** | `test_03_main_owned_source_lost_exit_3` |
| 4 | `test_04_main_owned_frame_format_changed_exit_0` | Omitted in C03 grouping -> **RESTORED** | `test_04_main_owned_frame_format_changed_exit_0` |
| 5 | `test_05_in_loop_hotkey_f9_equal_timer_stop_and_g_false` | Omitted in C03 grouping -> **RESTORED** | `test_05_in_loop_hotkey_f9_equal_timer_stop_and_g_false` |
| 6 | `test_06_async_ctrl_break_corroborated_clause_4a` | Omitted in C03 grouping -> **RESTORED** | `test_06_async_ctrl_break_corroborated_clause_4a` |
| 7 | `test_07_main_owned_signal_interrupt_b4a3_precas_race` | Omitted in C03 grouping -> **RESTORED** | `test_07_main_owned_signal_interrupt_b4a3_precas_race` |
| 8 | `test_08_pre_ready_init_failed_and_corroborated_rc4` | Grouped in `test_j3_...` | `test_08_pre_ready_init_failed_and_rc4_external_custody_vs_label_only` |
| 9 | `test_09_archived_ctrl_break_probe_and_complete_native_witness` | Grouped in `test_all_four_archived_rev5_synthetics` | `test_09_archived_ctrl_break_probe_and_complete_native_witness` |
| 10 | `test_10_reject_duration_elapsed_with_g_false_lt_timer_stop` | Omitted in C03 grouping -> **RESTORED** | `test_10_reject_duration_elapsed_with_g_false_lt_timer_stop` |
| 11 | `test_11_reject_uncorroborated_source_lost_with_g_false_lt_timer_stop` | Omitted in C03 grouping -> **RESTORED** | `test_11_reject_uncorroborated_source_lost_with_g_false_lt_timer_stop` |
| 12 | `test_12_reject_async_signal_interrupt_when_g_false_neq_sig_qpc` | Omitted in C03 grouping -> **RESTORED** | `test_12_reject_async_signal_interrupt_when_g_false_neq_sig_qpc` |
| 13 | `test_13_reject_signal_interrupt_with_null_subtype` | Omitted in C03 grouping -> **RESTORED** | `test_13_reject_signal_interrupt_with_null_subtype` |
| 14 | `test_14_reject_duration_elapsed_with_illegal_exit_code_3` | Omitted in C03 grouping -> **RESTORED** | `test_14_reject_duration_elapsed_with_illegal_exit_code_3` |
| 15 | `test_15_reject_duration_elapsed_with_competing_stop_at_or_before_g_false` | Omitted in C03 grouping -> **RESTORED** | `test_15_reject_duration_elapsed_with_competing_stop_at_or_before_g_false` |
| 16 | `test_16_reject_cap_join_before_timer_stop_on_async_signal` | Omitted in C03 grouping -> **RESTORED** | `test_16_reject_cap_join_before_timer_stop_on_async_signal` |
| 17 | `test_17_reject_os_stop_ge_end_anchor` | Omitted in C03 grouping -> **RESTORED** | `test_17_reject_os_stop_ge_end_anchor` |
| 18 | `test_18_reject_negative_or_inconsistent_drain_duration_ms` | Omitted in C03 grouping -> **RESTORED** | `test_18_reject_negative_or_inconsistent_drain_duration_ms` |
| 19 | `test_19_reject_boolean_as_integer_and_missing_fields` | Grouped in `test_preserved_...` | `test_19_reject_boolean_as_integer_and_missing_fields` |
| 20 | `test_i1_reject_shutdown_event_before_process_origin` | Grouped in `test_preserved_...` | `test_20_i1_reject_shutdown_event_before_process_origin` |
| 21 | `test_i2_reject_duration_elapsed_after_end_and_non_signal_beyond_bounds` | Grouped in `test_preserved_...` | `test_21_i2_reject_duration_elapsed_after_end_and_non_signal_beyond_bounds` |
| 22 | `test_i2_legitimate_delayed_signal_before_end_vs_post_end_unbounded_seal` | Grouped in `test_preserved_...` | `test_22_i2_legitimate_delayed_signal_before_end_vs_post_end_unbounded_seal` |
| 23 | `test_i3_reject_contradictory_final_submission` | Grouped in `test_preserved_...` | `test_23_i3_reject_contradictory_final_submission` |
| 24 | `test_i4_no_boolean_corroboration_parameter_and_missing_expectations` | Grouped in `test_j3_...` | `test_24_i4_no_boolean_corroboration_parameter_and_missing_expectations` |
| 25 | `test_schedule_f_classified_as_limited_probe_never_complete_witness` | Grouped in `test_preserved_...` | `test_25_schedule_f_classified_as_limited_probe_never_complete_witness` |
| 26 | `test_dependency_pinning_rejects_substitution_tamper_missing_and_ignores_sys_modules` | Grouped in `test_preserved_...` | `test_26_dependency_pinning_rejects_substitution_tamper_missing` |
| 27 | `test_v1_v2_v3_v5_and_strict_json_preserved` | Grouped in `test_preserved_...` | `test_27_v1_v2_v3_v5_and_strict_json_preserved` |
| 28 | `test_all_four_archived_rev5_synthetic_attempts` | Kept | `test_28_all_four_archived_rev5_synthetic_attempts` |
| 29–34 | *New in Candidate03/04* | J1, J2, J3 + C04 attestation & custody | `test_29_j1_malformed_config_camera`, `test_30_j2_contradictory_recorder_mutations`, `test_31_c04_empty_partial_unknown_campaign_attestation`, `test_32_c04_rc4_caller_label_vs_verified_external_custody`, `test_33_zero_ast_asserts`, `test_34_portability_separation_note` |

open Types

let created_code = 0xffff_ffff

type encoding =
  | Exact of int
  | Coarse of int list

let account_encoding = function
  | Account_created -> Exact created_code
  | Account_linked_event_failed -> Exact 1
  | Account_linked_event_chain_open -> Exact 2
  | Account_timestamp_must_be_zero -> Exact 3
  | Account_id_must_not_be_zero -> Exact 6
  | Account_id_must_not_be_int_max -> Exact 7
  | Account_flags_are_mutually_exclusive -> Exact 8
  | Account_debits_pending_must_be_zero -> Exact 9
  | Account_debits_posted_must_be_zero -> Exact 10
  | Account_credits_pending_must_be_zero -> Exact 11
  | Account_credits_posted_must_be_zero -> Exact 12
  | Account_ledger_must_not_be_zero -> Exact 13
  | Account_code_must_not_be_zero -> Exact 14
  | Account_exists_with_different_flags -> Exact 15
  | Account_exists_with_different_user_data_128 -> Exact 16
  | Account_exists_with_different_user_data_64 -> Exact 17
  | Account_exists_with_different_user_data_32 -> Exact 18
  | Account_exists_with_different_ledger -> Exact 19
  | Account_exists_with_different_code -> Exact 20
  | Account_exists -> Exact 21
  | Account_imported_event_expected -> Exact 22
  | Account_imported_event_not_expected -> Exact 23
  | Account_imported_timestamp_out_of_range -> Exact 24
  | Account_imported_timestamp_must_not_advance -> Exact 25
  | Account_imported_timestamp_must_not_regress -> Exact 26
;;

let transfer_encoding = function
  | Transfer_created -> Exact created_code
  | Transfer_linked_event_failed -> Exact 1
  | Transfer_linked_event_chain_open -> Exact 2
  | Transfer_timestamp_must_be_zero -> Exact 3
  | Transfer_id_must_not_be_zero -> Exact 5
  | Transfer_id_must_not_be_int_max -> Exact 6
  | Transfer_flags_are_mutually_exclusive -> Exact 7
  | Transfer_debit_account_id_must_not_be_zero -> Exact 8
  | Transfer_debit_account_id_must_not_be_int_max -> Exact 9
  | Transfer_credit_account_id_must_not_be_zero -> Exact 10
  | Transfer_credit_account_id_must_not_be_int_max -> Exact 11
  | Transfer_accounts_must_be_different -> Exact 12
  | Transfer_pending_id_must_be_zero -> Exact 13
  | Transfer_pending_id_must_not_be_zero -> Exact 14
  | Transfer_pending_id_must_not_be_int_max -> Exact 15
  | Transfer_pending_id_must_be_different -> Exact 16
  | Transfer_timeout_reserved_for_pending_transfer -> Exact 17
  | Transfer_ledger_must_not_be_zero -> Exact 19
  | Transfer_code_must_not_be_zero -> Exact 20
  | Transfer_debit_account_not_found -> Exact 21
  | Transfer_credit_account_not_found -> Exact 22
  | Transfer_accounts_must_have_same_ledger -> Exact 23
  | Transfer_must_have_same_ledger_as_accounts -> Exact 24
  | Transfer_pending_transfer_not_found -> Exact 25
  | Transfer_pending_transfer_not_pending -> Exact 26
  | Transfer_pending_transfer_has_different_accounts -> Coarse [ 27; 28 ]
  | Transfer_pending_transfer_has_different_ledger -> Exact 29
  | Transfer_pending_transfer_has_different_code -> Exact 30
  | Transfer_exceeds_pending_transfer_amount -> Exact 31
  | Transfer_pending_transfer_has_different_amount -> Exact 32
  | Transfer_pending_transfer_already_posted -> Exact 33
  | Transfer_pending_transfer_already_voided -> Exact 34
  | Transfer_pending_transfer_expired -> Exact 35
  | Transfer_exists_with_different_request ->
    Coarse [ 36; 37; 38; 39; 40; 41; 42; 43; 44; 45; 67 ]
  | Transfer_exists -> Exact 46
  | Transfer_overflows_balance -> Coarse [ 47; 48; 49; 50; 51; 52 ]
  | Transfer_overflows_timeout -> Exact 53
  | Transfer_exceeds_credits -> Exact 54
  | Transfer_exceeds_debits -> Exact 55
  | Transfer_imported_event_expected -> Exact 56
  | Transfer_imported_event_not_expected -> Exact 57
  | Transfer_imported_timestamp_out_of_range -> Exact 58
  | Transfer_imported_timestamp_must_not_advance -> Exact 59
  | Transfer_imported_timestamp_must_not_regress -> Exact 60
  | Transfer_imported_timeout_must_be_zero -> Exact 63
  | Transfer_closing_transfer_must_be_pending -> Exact 64
  | Transfer_account_already_closed -> Coarse [ 65; 66 ]
  | Transfer_id_already_failed -> Exact 68
;;

let account_statuses : create_account_status list =
  [ Account_created
  ; Account_linked_event_failed
  ; Account_linked_event_chain_open
  ; Account_timestamp_must_be_zero
  ; Account_id_must_not_be_zero
  ; Account_id_must_not_be_int_max
  ; Account_flags_are_mutually_exclusive
  ; Account_debits_pending_must_be_zero
  ; Account_debits_posted_must_be_zero
  ; Account_credits_pending_must_be_zero
  ; Account_credits_posted_must_be_zero
  ; Account_ledger_must_not_be_zero
  ; Account_code_must_not_be_zero
  ; Account_exists_with_different_flags
  ; Account_exists_with_different_user_data_128
  ; Account_exists_with_different_user_data_64
  ; Account_exists_with_different_user_data_32
  ; Account_exists_with_different_ledger
  ; Account_exists_with_different_code
  ; Account_exists
  ; Account_imported_event_expected
  ; Account_imported_event_not_expected
  ; Account_imported_timestamp_out_of_range
  ; Account_imported_timestamp_must_not_advance
  ; Account_imported_timestamp_must_not_regress
  ]
;;

let transfer_statuses : create_transfer_status list =
  [ Transfer_created
  ; Transfer_linked_event_failed
  ; Transfer_linked_event_chain_open
  ; Transfer_timestamp_must_be_zero
  ; Transfer_id_must_not_be_zero
  ; Transfer_id_must_not_be_int_max
  ; Transfer_flags_are_mutually_exclusive
  ; Transfer_debit_account_id_must_not_be_zero
  ; Transfer_debit_account_id_must_not_be_int_max
  ; Transfer_credit_account_id_must_not_be_zero
  ; Transfer_credit_account_id_must_not_be_int_max
  ; Transfer_accounts_must_be_different
  ; Transfer_pending_id_must_be_zero
  ; Transfer_pending_id_must_not_be_zero
  ; Transfer_pending_id_must_not_be_int_max
  ; Transfer_pending_id_must_be_different
  ; Transfer_timeout_reserved_for_pending_transfer
  ; Transfer_ledger_must_not_be_zero
  ; Transfer_code_must_not_be_zero
  ; Transfer_debit_account_not_found
  ; Transfer_credit_account_not_found
  ; Transfer_accounts_must_have_same_ledger
  ; Transfer_must_have_same_ledger_as_accounts
  ; Transfer_pending_transfer_not_found
  ; Transfer_pending_transfer_not_pending
  ; Transfer_pending_transfer_has_different_accounts
  ; Transfer_pending_transfer_has_different_ledger
  ; Transfer_pending_transfer_has_different_code
  ; Transfer_exceeds_pending_transfer_amount
  ; Transfer_pending_transfer_has_different_amount
  ; Transfer_pending_transfer_already_posted
  ; Transfer_pending_transfer_already_voided
  ; Transfer_pending_transfer_expired
  ; Transfer_exists_with_different_request
  ; Transfer_exists
  ; Transfer_overflows_balance
  ; Transfer_overflows_timeout
  ; Transfer_exceeds_credits
  ; Transfer_exceeds_debits
  ; Transfer_imported_event_expected
  ; Transfer_imported_event_not_expected
  ; Transfer_imported_timestamp_out_of_range
  ; Transfer_imported_timestamp_must_not_advance
  ; Transfer_imported_timestamp_must_not_regress
  ; Transfer_imported_timeout_must_be_zero
  ; Transfer_closing_transfer_must_be_pending
  ; Transfer_account_already_closed
  ; Transfer_id_already_failed
  ]
;;

let to_code_of encoding status =
  match encoding status with
  | Exact code -> Some code
  | Coarse _ -> None
;;

let codes_of encoding status =
  match encoding status with
  | Exact code -> [ code ]
  | Coarse codes -> codes
;;

let of_code_of statuses encoding code =
  List.find_opt (fun status -> List.mem code (codes_of encoding status)) statuses
;;

let account_to_code = to_code_of account_encoding
let account_codes = codes_of account_encoding
let account_of_code = of_code_of account_statuses account_encoding
let transfer_to_code = to_code_of transfer_encoding
let transfer_codes = codes_of transfer_encoding
let transfer_of_code = of_code_of transfer_statuses transfer_encoding

let transfer_status_transient = function
  | Transfer_debit_account_not_found
  | Transfer_credit_account_not_found
  | Transfer_pending_transfer_not_found
  | Transfer_account_already_closed
  | Transfer_exceeds_credits
  | Transfer_exceeds_debits -> true
  | Transfer_created
  | Transfer_exists
  | Transfer_linked_event_failed
  | Transfer_linked_event_chain_open
  | Transfer_imported_event_expected
  | Transfer_imported_event_not_expected
  | Transfer_timestamp_must_be_zero
  | Transfer_id_must_not_be_zero
  | Transfer_id_must_not_be_int_max
  | Transfer_id_already_failed
  | Transfer_exists_with_different_request
  | Transfer_flags_are_mutually_exclusive
  | Transfer_debit_account_id_must_not_be_zero
  | Transfer_debit_account_id_must_not_be_int_max
  | Transfer_credit_account_id_must_not_be_zero
  | Transfer_credit_account_id_must_not_be_int_max
  | Transfer_accounts_must_be_different
  | Transfer_pending_id_must_be_zero
  | Transfer_pending_id_must_not_be_zero
  | Transfer_pending_id_must_not_be_int_max
  | Transfer_pending_id_must_be_different
  | Transfer_timeout_reserved_for_pending_transfer
  | Transfer_closing_transfer_must_be_pending
  | Transfer_ledger_must_not_be_zero
  | Transfer_code_must_not_be_zero
  | Transfer_accounts_must_have_same_ledger
  | Transfer_must_have_same_ledger_as_accounts
  | Transfer_pending_transfer_not_pending
  | Transfer_pending_transfer_has_different_accounts
  | Transfer_pending_transfer_has_different_ledger
  | Transfer_pending_transfer_has_different_code
  | Transfer_exceeds_pending_transfer_amount
  | Transfer_pending_transfer_has_different_amount
  | Transfer_pending_transfer_already_posted
  | Transfer_pending_transfer_already_voided
  | Transfer_pending_transfer_expired
  | Transfer_overflows_balance
  | Transfer_overflows_timeout
  | Transfer_imported_timestamp_out_of_range
  | Transfer_imported_timestamp_must_not_advance
  | Transfer_imported_timestamp_must_not_regress
  | Transfer_imported_timeout_must_be_zero -> false
;;

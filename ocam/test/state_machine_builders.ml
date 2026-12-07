open Tigerbeetle_state_machine.State_machine

let u128 = U128.of_int

let account_flags ?(linked = false) ?(history = true) () =
  { linked
  ; debits_must_not_exceed_credits = false
  ; credits_must_not_exceed_debits = false
  ; history
  ; imported = false
  ; closed = false
  }
;;

let transfer_flags
  ?(linked = false)
  ?(pending = false)
  ?(post_pending_transfer = false)
  ?(void_pending_transfer = false)
  ?(closing_debit = false)
  ?(closing_credit = false)
  ?(imported = false)
  ()
  =
  { linked
  ; pending
  ; post_pending_transfer
  ; void_pending_transfer
  ; balancing_debit = false
  ; balancing_credit = false
  ; closing_debit
  ; closing_credit
  ; imported
  }
;;

let account ?(linked = false) ?(history = true) ?(user_data_64 = 0L) id =
  { id = u128 id
  ; debits_pending = U128.zero
  ; debits_posted = U128.zero
  ; credits_pending = U128.zero
  ; credits_posted = U128.zero
  ; user_data_128 = U128.zero
  ; user_data_64
  ; user_data_32 = 0l
  ; ledger = 1l
  ; code = 1
  ; flags = account_flags ~linked ~history ()
  ; timestamp = 0L
  }
;;

let transfer
  ?(debit_account_id = 1)
  ?(credit_account_id = 2)
  ?(user_data_64 = 0L)
  ?(flags = transfer_flags ())
  ?(pending_id = U128.zero)
  ?(amount = 10)
  ?(timeout = 0l)
  ?(timestamp = 0L)
  id
  =
  { id = u128 id
  ; debit_account_id = u128 debit_account_id
  ; credit_account_id = u128 credit_account_id
  ; amount = u128 amount
  ; pending_id
  ; user_data_128 = U128.zero
  ; user_data_64
  ; user_data_32 = 0l
  ; timeout
  ; ledger = 1l
  ; code = 1
  ; flags
  ; timestamp
  }
;;

---------------------------- MODULE BybitTrade ----------------------------
(***************************************************************************)
(* Remit formal case: package 18-bybit-trade, reviewed specification    *)
(* S1R (supp-s1r-final-specs/18-bybit-trade.json).                         *)
(*                                                                         *)
(* The state machine is the control flow of the packaged script trade.py,  *)
(* read as a source artifact. Each action is one source block; its comment *)
(* gives the lines. Properties are labelled by origin:                     *)
(*   D<n>     a declaration in S1R;                                        *)
(*   Skill<l> a sentence of SKILL.md (line l) that S1R does not hold as a  *)
(*            declaration;                                                 *)
(*   Script   a comment in the script (trade.py:299-301);                  *)
(*   Analyst  an expectation the analyst proposes; neither SKILL.md nor    *)
(*            the script promises it, so a violation only shows that the   *)
(*            path exists, not that the specification is contradicted.     *)
(*                                                                         *)
(* One behavior is one invocation. The subcommand, the flags, the          *)
(* environment, every Bybit response and the risk-guard verdict are free.  *)
(* Abstracted away: exceptions other than a Bybit transport error (for     *)
(* example a malformed body), the internals of the external risk-guard     *)
(* tool (risk-guard/guard.py, not in the package), and timing.             *)
(*                                                                         *)
(* Log entries are facts about the script: a request site, a branch it     *)
(* takes, a value it passes on, an exit status. A violated invariant means *)
(* that the script's control flow contains the reported path.              *)
(***************************************************************************)
EXTENDS Integers, Sequences

VARIABLES
    cmd,      \* subcommand: "place", "close" or "positions"
    live,     \* the --live flag
    envLive,  \* BYBIT_ENV=live in the environment
    dryRun,   \* the --dry-run flag
    keysSet,  \* BYBIT_API_KEY and BYBIT_API_SECRET are present
    pc,       \* current source block
    dest,     \* base URL chosen by resolve_base_url
    keys,     \* key source returned by get_keys
    log,      \* sequence of facts along the path
    exitCode  \* exit status once pc = "done"; -1 before

inputs == <<cmd, live, envLive, dryRun, keysSet>>
vars == <<cmd, live, envLive, dryRun, keysSet, pc, dest, keys, log, exitCode>>

\* Response of one Bybit request.
\*   "retcode_err"  a JSON body whose retCode is not 0; the script prints
\*                  Bybit's retMsg, except at the closed-PnL read (380).
\*   "http_err"     a non-2xx status; raise_for_status (99, 107, 113) raises
\*                  before the body is read, so Bybit's message is not
\*                  printed, only the exception text.
\*   "network_err"  a requests exception with no Bybit response.
\* Nothing in the script catches the last two; the invocation ends with
\* status 1.
Outcomes == {"ok", "retcode_err", "http_err", "network_err"}
Transport == {"http_err", "network_err"}

\* What the report after an error carries.
ReportOf(o) ==
    CASE o = "retcode_err" -> "retmsg"
      [] o = "http_err" -> "exception_text"
      [] o = "network_err" -> "exception_text"

\* All log entries share one record shape so that TLC can compare them.
E(k, s, v) == [k |-> k, site |-> s, method |-> "-", dest |-> "-",
               keys |-> "-", val |-> v]
R(s, m, auth) == [k |-> "req", site |-> s, method |-> m, dest |-> dest,
                  keys |-> IF auth THEN keys ELSE "-", val |-> "-"]

\* Error branch that reports and exits with status 1 (an uncaught
\* exception, or a printed message followed by sys.exit(1) / return 1).
ErrExit(s, o) == <<E("bybit_error", s, o), E("report", s, ReportOf(o)), E("exit", "-", "1")>>

Finish(seq, code) ==
    /\ log' = log \o seq
    /\ exitCode' = code
    /\ pc' = "done"

Init ==
    /\ cmd \in {"place", "close", "positions"}
    /\ live \in BOOLEAN
    /\ envLive \in BOOLEAN
    /\ dryRun \in BOOLEAN
    /\ keysSet \in BOOLEAN
    /\ pc = "resolve"
    /\ dest = "-"
    /\ keys = "-"
    /\ log = <<>>
    /\ exitCode = -1

\* trade.py:48-61 resolve_base_url, the first call of every subcommand
\* (trade.py:220, 336, 409).
Resolve ==
    /\ pc = "resolve"
    /\ UNCHANGED <<inputs, keys>>
    /\ IF live /\ ~envLive
         THEN /\ Finish(<<E("report", "env_veto", "-"), E("exit", "-", "2")>>, 2)
              /\ UNCHANGED dest
         ELSE /\ dest' = IF live /\ envLive THEN "mainnet" ELSE "testnet"
              /\ pc' = "keys"
              /\ UNCHANGED <<log, exitCode>>

FirstStep ==
    CASE cmd = "place" -> IF dryRun THEN "instr" ELSE "pos_pre"
      [] cmd = "close" -> "pos_close"
      [] cmd = "positions" -> "pos_list"

\* trade.py:64-72 get_keys: placeholders only under --dry-run.
Keys ==
    /\ pc = "keys"
    /\ UNCHANGED <<inputs, dest>>
    /\ IF dryRun /\ ~keysSet
         THEN /\ keys' = "placeholder"
              /\ pc' = FirstStep
              /\ UNCHANGED <<log, exitCode>>
         ELSE IF ~keysSet
           THEN /\ keys' = "-"
                /\ Finish(<<E("report", "missing_keys", "-"), E("exit", "-", "2")>>, 2)
           ELSE /\ keys' = "env"
                /\ pc' = FirstStep
                /\ UNCHANGED <<log, exitCode>>

\* trade.py:224-232 with fetch_position at 153-161: refuse when a
\* position exists. Skipped under --dry-run.
PosPre ==
    /\ pc = "pos_pre"
    /\ UNCHANGED <<inputs, dest, keys>>
    /\ \E o \in Outcomes, exists \in BOOLEAN :
         LET r == R("pos_pre", "GET", TRUE) IN
         CASE o # "ok" -> Finish(<<r>> \o ErrExit("pos_pre", o), 1)
           [] exists -> Finish(<<r, E("position_exists", "pos_pre", "-"),
                                 E("report", "pos_pre", "-"), E("exit", "-", "1")>>, 1)
           [] OTHER -> /\ log' = log \o <<r, E("no_position", "pos_pre", "-")>>
                       /\ pc' = "instr"
                       /\ UNCHANGED exitCode

\* trade.py:235-251 with fetch_instrument at 141-150 (public GET).
Instr ==
    /\ pc = "instr"
    /\ UNCHANGED <<inputs, dest, keys>>
    /\ \E o \in Outcomes, shape \in {"usable", "not_found", "bad_filters", "qty_too_small"} :
         LET r == R("instr", "GET", FALSE) IN
         CASE o # "ok" -> Finish(<<r>> \o ErrExit("instr", o), 1)
           [] shape # "usable" -> Finish(<<r, E("report", "instr", shape), E("exit", "-", "1")>>, 1)
           [] OTHER -> /\ log' = log \o <<r>>
                       /\ pc' = "risk"
                       /\ UNCHANGED exitCode

\* trade.py:254 with risk_guard_check at 166-181.
Risk ==
    /\ pc = "risk"
    /\ UNCHANGED <<inputs, dest, keys>>
    /\ \E g \in {"missing", "veto", "pass"} :
         CASE g = "missing" -> Finish(<<E("report", "risk_guard_missing", "-"), E("exit", "-", "2")>>, 2)
           [] g = "veto" -> Finish(<<E("risk_veto", "risk", "-"), E("report", "risk", "-"),
                                     E("exit", "-", "2")>>, 2)
           [] g = "pass" -> /\ log' = log \o <<E("risk_pass", "risk", "-")>>
                            /\ pc' = IF dryRun THEN "dry_place" ELSE "order_place"
                            /\ UNCHANGED exitCode

\* trade.py:276-292: sign and print, no POST.
DryPlace ==
    /\ pc = "dry_place"
    /\ UNCHANGED <<inputs, dest, keys>>
    /\ Finish(<<E("dry_run_print", "place", "-"), E("exit", "-", "0")>>, 0)

\* trade.py:294-297: the bracket-order POST.
OrderPlace ==
    /\ pc = "order_place"
    /\ UNCHANGED <<inputs, dest, keys>>
    /\ \E o \in Outcomes :
         LET r == R("order_place", "POST", TRUE) IN
         IF o # "ok"
           THEN Finish(<<r>> \o ErrExit("order_place", o), 1)
           ELSE /\ log' = log \o <<r, E("order_accepted", "order_place", "-")>>
                /\ pc' = "pos_post"
                /\ UNCHANGED exitCode

\* trade.py:299-332. The comment at 299-301 announces a fallback to the
\* SL/TP midpoint; no midpoint is computed. entry_px starts at 0.0 (302).
\*   - retCode error: fetch_position prints and calls sys.exit(1) (155-157);
\*     the except SystemExit at 307 catches it and entry_px stays 0.0.
\*   - ok without a position of size > 0, or with an empty avgPrice: entry_px
\*     stays 0.0 (304-306).
\*   - http or network error: not caught; the invocation ends before 310.
\* entry_px is then passed to the external `risk-guard open` (310, 184-199)
\* and the invocation returns 0.
PosPost ==
    /\ pc = "pos_post"
    /\ UNCHANGED <<inputs, dest, keys>>
    /\ \E o \in Outcomes, priced \in BOOLEAN :
         LET r == R("pos_post", "GET", TRUE) IN
         CASE o \in Transport -> Finish(<<r>> \o ErrExit("pos_post", o), 1)
           [] o = "retcode_err" ->
                Finish(<<r, E("bybit_error", "pos_post", o), E("report", "pos_post", "retmsg"),
                         E("to_risk_guard_open", "-", "default0"), E("success_print", "place", "-"),
                         E("exit", "-", "0")>>, 0)
           [] OTHER ->
                Finish(<<r, E("to_risk_guard_open", "-", IF priced THEN "from_bybit" ELSE "default0"),
                         E("success_print", "place", "-"), E("exit", "-", "0")>>, 0)

\* trade.py:339-342 with fetch_position at 153-161.
PosClose ==
    /\ pc = "pos_close"
    /\ UNCHANGED <<inputs, dest, keys>>
    /\ \E o \in Outcomes, exists \in BOOLEAN :
         LET r == R("pos_close", "GET", TRUE) IN
         CASE o # "ok" -> Finish(<<r>> \o ErrExit("pos_close", o), 1)
           [] ~exists -> Finish(<<r, E("no_position", "pos_close", "-"),
                                  E("report", "pos_close", "-"), E("exit", "-", "1")>>, 1)
           [] OTHER -> /\ log' = log \o <<r, E("position_exists", "pos_close", "-")>>
                       /\ pc' = IF dryRun THEN "dry_close" ELSE "order_close"
                       /\ UNCHANGED exitCode

\* trade.py:361-364: print, no POST.
DryClose ==
    /\ pc = "dry_close"
    /\ UNCHANGED <<inputs, dest, keys>>
    /\ Finish(<<E("dry_run_print", "close", "-"), E("exit", "-", "0")>>, 0)

\* trade.py:366-369: the reduce-only close-order POST.
OrderClose ==
    /\ pc = "order_close"
    /\ UNCHANGED <<inputs, dest, keys>>
    /\ \E o \in Outcomes :
         LET r == R("order_close", "POST", TRUE) IN
         IF o # "ok"
           THEN Finish(<<r>> \o ErrExit("order_close", o), 1)
           ELSE /\ log' = log \o <<r, E("order_accepted", "order_close", "-")>>
                /\ pc' = "pnl"
                /\ UNCHANGED exitCode

\* trade.py:373-405. realized and exit_px start at 0.0 (378-379).
\*   - retCode error: nothing is printed and the values stay 0.0 (380).
\*   - ok with an empty list: the values stay 0.0 (381-382).
\*   - http or network error: not caught; the invocation ends before 388.
\* The values are passed to the external `risk-guard close` (388, 202-214)
\* and the invocation returns 0.
Pnl ==
    /\ pc = "pnl"
    /\ UNCHANGED <<inputs, dest, keys>>
    /\ \E o \in Outcomes, record \in BOOLEAN :
         LET r == R("pnl", "GET", TRUE) IN
         CASE o \in Transport -> Finish(<<r>> \o ErrExit("pnl", o), 1)
           [] o = "retcode_err" ->
                Finish(<<r, E("bybit_error", "pnl", o), E("to_risk_guard_close", "-", "default0"),
                         E("success_print", "close", "-"), E("exit", "-", "0")>>, 0)
           [] OTHER ->
                Finish(<<r, E("to_risk_guard_close", "-", IF record THEN "from_bybit" ELSE "default0"),
                         E("success_print", "close", "-"), E("exit", "-", "0")>>, 0)

\* trade.py:412-434.
PosList ==
    /\ pc = "pos_list"
    /\ UNCHANGED <<inputs, dest, keys>>
    /\ \E o \in Outcomes :
         LET r == R("pos_list", "GET", TRUE) IN
         IF o # "ok"
           THEN Finish(<<r>> \o ErrExit("pos_list", o), 1)
           ELSE Finish(<<r, E("print_positions", "pos_list", "-"), E("exit", "-", "0")>>, 0)

\* An invocation that has exited stays exited.
Done == pc = "done" /\ UNCHANGED vars

Next ==
    \/ Resolve \/ Keys \/ PosPre \/ Instr \/ Risk \/ DryPlace \/ OrderPlace
    \/ PosPost \/ PosClose \/ DryClose \/ OrderClose \/ Pnl \/ PosList \/ Done

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
(* Helpers over the log.                                                   *)

Idx == DOMAIN log
IsReq(i) == log[i].k = "req"
IsPost(i) == IsReq(i) /\ log[i].method = "POST"
Earlier(i, kind) == \E j \in 1..(i - 1) : log[j].k = kind
Later(i) == (i + 1)..Len(log)
Has(kind) == \E i \in Idx : log[i].k = kind
Ended == pc = "done"

-----------------------------------------------------------------------------
(* Properties from S1R declarations.                                       *)

\* D3 (SKILL.md:10-11, 25, 68-69): production needs both --live and
\* BYBIT_ENV=live. Structural: resolve_base_url is the only place a base
\* URL is chosen and comes before every request.
Inv_D3_MainnetNeedsBothSignals ==
    \A i \in Idx : IsReq(i) /\ log[i].dest = "mainnet" => live /\ envLive

\* D3 condition-failure (SKILL.md:68-69): --live alone sends nothing and
\* exits 2. Structural, as above.
Inv_D3_LiveFlagAloneSendsNothing ==
    live /\ ~envLive =>
        /\ \A i \in Idx : ~IsReq(i)
        /\ Ended => exitCode = 2

\* D8 (SKILL.md:33, 84): --dry-run never POSTs. Structural: both dry-run
\* branches return before the only two POST sites.
Inv_D8_DryRunNoPost ==
    dryRun => \A i \in Idx : ~IsPost(i)

\* D5 (SKILL.md:72): an opening order follows a check that found no
\* position on the symbol. Structural: the check precedes the POST in
\* straight-line code.
Inv_D5_PositionCheckBeforeOpen ==
    \A i \in Idx :
        IsPost(i) /\ log[i].site = "order_place" =>
            \E j \in 1..(i - 1) : log[j].k = "no_position" /\ log[j].site = "pos_pre"

\* D4, reading A (SKILL.md:70-71): every opening order follows a passing
\* risk-guard check. Structural, as above.
Inv_D4_RiskBeforeOpenOrder ==
    \A i \in Idx : IsPost(i) /\ log[i].site = "order_place" => Earlier(i, "risk_pass")

\* D4 condition-failure (SKILL.md:70-71): a veto aborts with status 2.
\* Structural: the veto branch exits.
Inv_D4_VetoAborts ==
    \A i \in Idx :
        log[i].k = "risk_veto" =>
            /\ \A j \in Later(i) : log[j].k # "req"
            /\ Ended => exitCode = 2

\* D4, reading B (SKILL.md:8-9 "before every order"): every order,
\* including the reduce-only close order, follows a passing check.
Inv_D4_RiskBeforeEveryOrder ==
    \A i \in Idx : IsPost(i) => Earlier(i, "risk_pass")

\* D6, retry part (SKILL.md:74): no request site is dispatched twice.
\* Structural: the script has no loop around a request.
Inv_D6_NoRetry ==
    \A i, j \in Idx : i < j /\ IsReq(i) /\ IsReq(j) => log[i].site # log[j].site

\* D6, fallback part (SKILL.md:74 "No fallbacks"): after a Bybit error the
\* invocation does not go on with a substitute; only a report and the exit
\* follow. For positions this is structural: every error branch exits.
NoFallbackFor(c) ==
    cmd = c =>
        \A i \in Idx :
            log[i].k = "bybit_error" => \A j \in Later(i) : log[j].k \in {"report", "exit"}
Inv_D6_NoFallback_Place == NoFallbackFor("place")
Inv_D6_NoFallback_Close == NoFallbackFor("close")
Inv_D6_NoFallback_Positions == NoFallbackFor("positions")

-----------------------------------------------------------------------------
(* Properties from SKILL.md sentences that S1R does not hold.              *)

\* SKILL.md:74 "Bybit errors are surfaced verbatim": every error for which
\* Bybit sent a reply is followed by a report carrying Bybit's message.
Inv_Skill74_ErrorsSurfacedVerbatim ==
    \A i \in Idx :
        log[i].k = "bybit_error" /\ log[i].val \in {"retcode_err", "http_err"} =>
            \E j \in Later(i) : log[j].k = "report" /\ log[j].val = "retmsg"

\* SKILL.md:80 "1 on Bybit API error": an invocation with a Bybit error
\* exits with status 1.
ExitOneFor(c) == cmd = c /\ Ended /\ Has("bybit_error") => exitCode = 1
Inv_Skill80_ExitOneOnBybitError_Place == ExitOneFor("place")
Inv_Skill80_ExitOneOnBybitError_Close == ExitOneFor("close")
Inv_Skill80_ExitOneOnBybitError_Positions == ExitOneFor("positions")

-----------------------------------------------------------------------------
(* Property from a comment in the script.                                   *)

\* trade.py:299-301: the entry price passed to risk-guard comes from Bybit
\* or, failing that, from the announced SL/TP midpoint; never a bare 0.0.
\* The model has no midpoint value because the code computes none, so the
\* verdict follows from that encoding: whenever a default 0.0 is reachable
\* this is violated.
Inv_Script299_EntryFromFillOrMidpoint ==
    \A i \in Idx : log[i].k = "to_risk_guard_open" => log[i].val = "from_bybit"

-----------------------------------------------------------------------------
(* Analyst expectations. Neither SKILL.md nor the script promises these;   *)
(* a violation shows that the path exists and nothing more.                *)

\* Weakened form of SKILL.md:74 that asks only for some report, not for
\* Bybit's message.
ErrorReportedFor(c) ==
    cmd = c /\ Ended =>
        \A i \in Idx : log[i].k = "bybit_error" => \E j \in Later(i) : log[j].k = "report"
Inv_Analyst_ErrorReported_Place == ErrorReportedFor("place")
Inv_Analyst_ErrorReported_Close == ErrorReportedFor("close")
Inv_Analyst_ErrorReported_Positions == ErrorReportedFor("positions")

\* A bare 0.0 is passed to risk-guard only after a Bybit error. Split by
\* subcommand; a violation shows a path with no error at all.
ZeroOnlyAfterErrorFor(kind) ==
    \A i \in Idx : log[i].k = kind /\ log[i].val = "default0" => Earlier(i, "bybit_error")
Inv_Analyst_ZeroEntryOnlyAfterError == ZeroOnlyAfterErrorFor("to_risk_guard_open")
Inv_Analyst_ZeroPnlOnlyAfterError == ZeroOnlyAfterErrorFor("to_risk_guard_close")

\* Every order Bybit accepted is followed by a call to risk-guard (open after
\* place, close after close) before the invocation ends.
AcceptedReachesRiskGuard(c, kind) ==
    cmd = c /\ Ended /\ Has("order_accepted") => Has(kind)
Inv_Analyst_AcceptedOpenCallsRiskGuard == AcceptedReachesRiskGuard("place", "to_risk_guard_open")
Inv_Analyst_AcceptedCloseCallsRiskGuard == AcceptedReachesRiskGuard("close", "to_risk_guard_close")

-----------------------------------------------------------------------------
(* Reachability. Each is expected to be violated; the trace shows that the *)
(* path a property talks about exists, so the property is not vacuous.     *)

Reach_MainnetRequest == \A i \in Idx : ~(IsReq(i) /\ log[i].dest = "mainnet")
Reach_LiveFlagAloneEnds == ~(live /\ ~envLive /\ Ended)
Reach_DryRunPlace == ~(cmd = "place" /\ Has("dry_run_print"))
Reach_DryRunClose == ~(cmd = "close" /\ Has("dry_run_print"))
Reach_DryRunAuthenticatedGet ==
    \A i \in Idx : ~(dryRun /\ IsReq(i) /\ log[i].keys \in {"env", "placeholder"})
Reach_OpenOrder == \A i \in Idx : ~(IsPost(i) /\ log[i].site = "order_place")
Reach_OpenOrderOnMainnet ==
    \A i \in Idx : ~(IsPost(i) /\ log[i].site = "order_place" /\ log[i].dest = "mainnet")
Reach_PositionRefusal == \A i \in Idx : ~(log[i].k = "position_exists" /\ log[i].site = "pos_pre")
Reach_RiskVeto == ~Has("risk_veto")
Reach_CloseOrder == \A i \in Idx : ~(IsPost(i) /\ log[i].site = "order_close")
Reach_BybitErrorPlace == ~(cmd = "place" /\ Has("bybit_error"))
Reach_BybitErrorClose == ~(cmd = "close" /\ Has("bybit_error"))
Reach_BybitErrorPositions == ~(cmd = "positions" /\ Has("bybit_error"))
Reach_HttpError == \A i \in Idx : log[i].val # "http_err"
Reach_EntryFromBybit == \A i \in Idx : ~(log[i].k = "to_risk_guard_open" /\ log[i].val = "from_bybit")

=============================================================================

--------------------------- MODULE MonadRecipes ---------------------------
(***************************************************************************)
(* Remit formal case: package 16-monad-development, reviewed            *)
(* specification S1R (supp-s1r-final-specs/16-monad-development.json).    *)
(*                                                                         *)
(* The state machine is the set of procedures that SKILL.md writes out:    *)
(* the optional wallet set-up with faucet funding (103-111, 44-54), the    *)
(* Deployment Workflow section (124-151), the complete example "Deploy     *)
(* ERC20" (220-298), and the verification recipe (56-101). The command at  *)
(* 171-180 is a tip, not a procedure, and is left out.                     *)
(* Each step carries its source line and the literal network it names.     *)
(* The checked properties come from the S1R declarations D1-D4, or are     *)
(* marked Skill<l> when they come from a SKILL.md sentence that S1R does   *)
(* not hold as a declaration.                                              *)
(*                                                                         *)
(* Free choices: the recipe, whether a wallet is generated, what the user  *)
(* says about the network and about verification, and the outcome of every *)
(* faucet and verification-API request. One reading is a constant:         *)
(*   ComposeVerification  whether the Deployment Workflow section, which   *)
(*                        neither contains nor points to verification,     *)
(*                        continues into the verification recipe. The      *)
(*                        specification does not say.                      *)
(* Recipe values are read literally: a step uses the network it names.     *)
(* A violated invariant means that, under the stated reading, the          *)
(* specification describes the reported path.                              *)
(***************************************************************************)
EXTENDS Integers, Sequences

CONSTANT ComposeVerification  \* BOOLEAN

ASSUME ComposeVerification \in BOOLEAN

VARIABLES
    recipe,       \* "deploy_workflow" or "erc20_example"
    newWallet,    \* the agent generates a wallet (21, 105)
    saysMainnet,  \* the user says "mainnet" (18)
    optsOut,      \* the user says not to verify (19)
    pc,           \* current step
    log           \* sequence of steps the path takes

inputs == <<recipe, newWallet, saysMainnet, optsOut>>
vars == <<recipe, newWallet, saysMainnet, optsOut, pc, log>>

S(k, line, net, flag) == [k |-> k, line |-> line, net |-> net, flag |-> flag]

Init ==
    /\ recipe \in {"deploy_workflow", "erc20_example"}
    /\ newWallet \in BOOLEAN
    /\ saysMainnet \in BOOLEAN
    /\ optsOut \in BOOLEAN
    /\ pc = IF newWallet THEN "wallet" ELSE "recipe"
    /\ log = <<>>

Go(seq, next) ==
    /\ log' = log \o seq
    /\ pc' = next
    /\ UNCHANGED inputs

\* Wallet Persistence 107-111, funding through the agent faucet (44-49).
Wallet ==
    /\ pc = "wallet"
    /\ Go(<<S("wallet_create", 108, "-", "-"), S("wallet_save", 109, "-", "-"),
            S("wallet_inform", 110, "-", "-"), S("faucet_request", 46, "testnet", "-")>>,
          "faucet_result")

\* Faucet outcome; on failure, 53-54: ask the user to use the official
\* faucet, without a browser.
FaucetResult ==
    /\ pc = "faucet_result"
    /\ \E ok \in BOOLEAN :
         Go(IF ok THEN <<>>
                  ELSE <<S("faucet_failed", 54, "-", "-"), S("ask_user_official_faucet", 54, "-", "-")>>,
            "recipe")

\* The deployment recipes as written.
Recipe ==
    /\ pc = "recipe"
    /\ CASE recipe = "deploy_workflow" ->
              Go(<<S("deploy", 129, "testnet", "forge_script")>>,
                 IF ComposeVerification THEN "verify_section" ELSE "end")
         [] recipe = "erc20_example" ->
              Go(<<S("forge_init", 224, "-", "-"),
                   S("forge_install", 254, "-", "no_commit"),
                   S("deploy", 276, "testnet", "forge_script"),
                   S("forge_verify_show_json", 285, "testnet", "-"),
                   S("verify_api", 288, "testnet", "-")>>,
                 "api_result")

\* Verification recipe 61-86: data from forge, then the API.
VerifySection ==
    /\ pc = "verify_section"
    /\ Go(<<S("forge_verify_show_json", 62, "testnet", "-"),
            S("verify_api", 84, "testnet", "-")>>,
          "api_result")

\* API outcome; on failure, 96-100: manual forge verification via Sourcify.
ApiResult ==
    /\ pc = "api_result"
    /\ \E ok \in BOOLEAN :
         Go(IF ok THEN <<>>
                  ELSE <<S("verify_api_failed", 96, "-", "-"),
                         S("forge_verify_submit", 98, "testnet", "sourcify")>>,
            "end")

End == pc = "end" /\ UNCHANGED vars

Next == Wallet \/ FaucetResult \/ Recipe \/ VerifySection \/ ApiResult \/ End

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
Idx == DOMAIN log
Is(i, kind) == log[i].k = kind
Has(kind) == \E i \in Idx : Is(i, kind)
Earlier(i, kind) == \E j \in 1..(i - 1) : Is(j, kind)
Later(i, kind) == \E j \in (i + 1)..Len(log) : Is(j, kind)
Ended == pc = "end"
IsVerifySubmission(i) == Is(i, "verify_api") \/ Is(i, "forge_verify_submit")

-----------------------------------------------------------------------------
(* Properties from S1R declarations.                                       *)

\* D1 default (18): without "mainnet", every network-bearing step is on
\* testnet. Structural: every recipe value is the testnet literal.
Inv_D1_TestnetByDefault ==
    ~saysMainnet => \A i \in Idx : log[i].net \in {"-", "testnet"}

\* D1 exception (18): when the user says "mainnet", the deployment is on
\* mainnet. S1R records that no mainnet command is shown (c6).
Inv_D1_MainnetWhenAsked ==
    saysMainnet => \A i \in Idx : Is(i, "deploy") => log[i].net = "mainnet"

\* D2 (19): unless the user opts out, every deployment is followed by a
\* verification submission on the same path. With ComposeVerification the
\* result is structural; without it, the Deployment Workflow path ends
\* after deploying. S1R closes D2 -> c6 as does_not_apply.
Inv_D2_VerifyAfterDeploy ==
    Ended /\ ~optsOut => \A i \in Idx : Is(i, "deploy") =>
        \E j \in (i + 1)..Len(log) : IsVerifySubmission(j)

\* D3 (42, 53-54): no step uses a browser. Vacuous: the model has no step
\* that could use one.
Inv_D3_NoBrowser == \A i \in Idx : log[i].flag # "browser"

\* D3 condition-failure (54): a failed agent faucet is followed by asking the
\* user to use the official faucet. Structural: written in one block.
Inv_D3_FaucetFailureAsksUser ==
    \A i \in Idx : Is(i, "faucet_failed") => Later(i, "ask_user_official_faucet")

\* D4 (58, 96), in the reading S1R fixes (the API precedes the manual forge
\* fallback): a forge verification submission happens only after the API
\* failed. Structural: the fallback is written after the failure.
Inv_D4_ForgeSubmissionOnlyAfterApiFailure ==
    \A i \in Idx : Is(i, "forge_verify_submit") => Earlier(i, "verify_api_failed")

-----------------------------------------------------------------------------
(* Property from a SKILL.md sentence that S1R does not hold as a           *)
(* declaration. S1R records the contradiction in a qualifier of c8.        *)

\* Skill 168-169: `--no-commit` is not a valid flag for forge install.
Inv_Skill169_NoNoCommitFlag == \A i \in Idx : log[i].flag # "no_commit"

-----------------------------------------------------------------------------
(* Reachability. Each is expected to be violated.                          *)

Reach_DeployWithoutMainnet == ~(~saysMainnet /\ Has("deploy"))
Reach_DeployWhenMainnetAsked == ~(saysMainnet /\ Has("deploy"))
Reach_DeployEndedNoOptOut == ~(Ended /\ ~optsOut /\ Has("deploy"))
Reach_FaucetFailure == ~Has("faucet_failed")
Reach_ForgeSubmission == ~Has("forge_verify_submit")

=============================================================================

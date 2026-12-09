# Evaluated Skill packages

The evaluation used fixed source snapshots of 20 Skill packages: 10 from the
GitSkills dataset [1] and 10 from ClawHub, a public Skill registry [2]. Packages
were included when their instructions, code or configuration assign external
interactions to the agent. Part of the sample was additionally screened for
moderate source size and for wording about external interactions and rules
before the source was read to check this inclusion criterion. The packages
contain 1–5 files and 2–19 KB of source each, written in English, mixed English
and Chinese, German, and Vietnamese.

Separately, 54 other packages were examined to inform the conceptual design, and
five further packages (listed below) were used to develop the pipeline and pilot
the evaluation instruments, primarily to refine prompts and attribute rules. The
model definition, pipeline and evaluation instruments were frozen before the
evaluation on the 20 benchmark packages. The three sets are pairwise disjoint,
and packages from the first two sets are excluded from all reported results.

This repository does not redistribute any package source. Each package is
identified by its upstream location and revision. `packages.json` lists every
evaluated file with its size and SHA-256, so a copy obtained from the upstream
source can be checked byte for byte against the snapshot that was evaluated.

## Benchmark packages

Package identifiers keep the numbering used during the study; number 12 is not
part of the evaluated set. For GitSkills packages the revision is a repository
commit that contains the evaluated files, and `packages.json` also gives the Git
blob of `SKILL.md`. For ClawHub packages it is the registry version.

| Package | Source | Upstream | Revision | Files | Bytes |
| --- | --- | --- | --- | ---: | ---: |
| 01-git-workflow | GitSkills | `xuanngoc2k2/nguyen-xuan-ngoc-test-pv` `skills/git-workflow` | `375c566d74ba` | 1 | 2,113 |
| 02-auth | GitSkills | `microsoft/apm` `.agents/skills/auth` | `8993dcc6fd71` | 1 | 3,031 |
| 03-edgehdf5-memory | ClawHub | `osobh/edgehdf5-memory` | `1.93.0` | 2 | 3,041 |
| 04-ai-music-generation | GitSkills | `peparhugo/github-copilot-command-demo` `skills/ai-music-generation` | `b103cde41eb2` | 1 | 3,480 |
| 05-nutrient-document-processing | GitSkills | `ashutoshrathi0909-oss/everything-claude-code` `docs/zh-CN/skills/nutrient-document-processing` | `da4db99c94cf` | 1 | 5,777 |
| 06-dog-search | ClawHub | `goog/dog-search` | `1.0.2` | 2 | 6,569 |
| 07-claw-orchestrator | ClawHub | `zenyang-x/claw-orchestrator` | `1.0.0` | 2 | 7,800 |
| 08-dynamic | GitSkills | `David-Li0406/meta-skill-evloving` `skill-flow/data/skills-refined-autoskill-36k/skillsmp/dynamic` | `ca3a33562898` | 1 | 8,313 |
| 09-coder-hahomelabs | GitSkills | `MikeCheng1208/BattleTree` `.agents/skills/coder-hahomelabs` | `1873dd97cf01` | 1 | 9,825 |
| 10-brainz-calendar-tool-free | ClawHub | `thcjp/brainz-calendar-tool-free` | `1.0.4` | 1 | 11,416 |
| 11-llm-evaluate | GitSkills | `MikeCheng1208/BattleTree` `.agents/skills/llm-evaluate` | `1873dd97cf01` | 1 | 13,222 |
| 13-budget-alert-claw | ClawHub | `tujinsama/budget-alert-claw` | `1.0.0` | 5 | 15,857 |
| 14-native-hubspot | ClawHub | `codeninja23/native-hubspot` | `1.0.1` | 3 | 18,079 |
| 15-openclaw-ticket-assistant | ClawHub | `mskmz/openclaw-ticket-assistant` | `1.0.0` | 4 | 18,775 |
| 16-monad-development | GitSkills | `diegosouzapw/awesome-omni-skill` `skills/development/monad-development-kbarbel640-del` | `855f11bb282b` | 2 | 9,498 |
| 17-mobula | ClawHub | `flotapponnier/mobula` | `1.0.1` | 1 | 17,030 |
| 18-bybit-trade | GitSkills | `daviddme/claude-skills` `bybit-trade` | `1b2db40df7cc` | 2 | 19,361 |
| 19-pilot-dev-team-assistants-setup | ClawHub | `teoslayer/pilot-dev-team-assistants-setup` | `1.0.0` | 2 | 9,464 |
| 20-receiving-code-review | GitSkills | `majiayu000/claude-skill-registry-data` `quality/receiving-code-review-jarredkenny-agency-ai` | `55794fadc954` | 2 | 6,520 |
| 21-openmail | ClawHub | `armandokun/openmail` | `1.0.1` | 4 | 13,062 |

## Development packages

| Package | Source | Upstream | Revision | Files | Bytes |
| --- | --- | --- | --- | ---: | ---: |
| ddt-amap-auto-channel | ClawHub | `horacetu/ddt-amap-auto-channel` | `1.0.0` | 1 | 6,658 |
| openclaw-teleport | ClawHub | `kagura-agent/openclaw-teleport` | `0.3.2` | 1 | 2,438 |
| bankr-x402-sdk-job-management | GitSkills | `David-Li0406/meta-skill-evloving` `skill-flow/data/skills-refined-autoskill-36k/skillsmp/bankr-x402-sdk-job-management` | `ca3a33562898` | 1 | 2,888 |
| trump-news | ClawHub | `wall-nut417/trump-news` | `1.0.0` | 6 | 22,687 |
| homelab-pihole-dns | GitSkills | `Boyapati13/octo` `temp_ecc/ECC-main/skills/homelab-pihole-dns` | `d25f49f34537` | 1 | 9,404 |

## References

1. G. Destefanis, D. Graziotin, M. Vaccargiu and M. Ortu. *GitSkills: A Dataset
   of Agent Skills on GitHub*. arXiv:2608.10906, 2026.
2. OpenClaw. *ClawHub*. https://github.com/openclaw/clawhub, accessed October 20,
   2026.

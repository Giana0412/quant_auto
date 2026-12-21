---
name: deploy
description: main 에 병합된 변경을 운영 클론(~/orca/projects/quant_auto, launchd 가 도는 곳)에 반영한다 — git pull --ff-only 와 반영 뒤 점검. PR 병합 뒤 "배포해", "운영에 반영" 요청에 쓴다.
disable-model-invocation: true
---

# 운영 클론 반영

운영 클론 `R=~/orca/projects/quant_auto`. 여기서는 **`git pull --ff-only` 만** 한다(훅이 다른 쓰기성 git 을 막는다).

1. 개발 클론에서 PR 이 `main` 에 병합됐는지 확인: `gh pr list --state merged --limit 3`.
2. 체인이 도는 중이면 기다린다: `$R/.automation/logs/.evening-chain.lock` 이 있고 그 PID 가 살아 있으면(`ps -p`) 반영하지 않는다.
3. `git -C $R status --short` — `macro-calendar.json` 수정은 정상. 그 밖의 수정이 있으면 멈추고 사용자에게 보여 준다.
4. `OLD=$(git -C $R rev-parse HEAD)` 로 지금 커밋을 적어 두고 `git -C $R pull --ff-only`. fast-forward 가 안 되면 멈추고 사용자에게 묻는다(운영 클론에 커밋이 생긴 것 — 고치지 않는다).
5. 반영 뒤 점검(운영 클론에서, 보내지 않는 것만):
   - `python3 $R/.automation/check_prompts.py`
   - 바뀐 셸 파일마다 `bash -n`
   - launchd plist 가 바뀌었으면(`git -C $R diff --name-only $OLD HEAD | grep launchd`) 다시 불러와야 한다고 사용자에게 알린다 — 직접 `launchctl` 로 바꾸지 않는다.
6. 보고: 반영한 커밋 범위(`git -C $R log --oneline $OLD..HEAD`, 비어 있으면 "이미 최신"), 점검 결과, 다음 체인 시각(매일 06:00 KST)에 처음 적용된다는 것.

# Handoff: stav k 24. 11. 2026 a jak pokračovat

Pro novou session (člověk i Claude) na jiném počítači. Doplňuje `docs/nasazeni.md`.

## Rychlý start v nové session

1. Naklonuj nebo pullni obě repa:
   - aplikační: `git@gitlab.com:Gh0stPh0enix/cluster-radar.git` (větev `main`)
   - infra: `git@gitlab.com:Gh0stPh0enix/metacentrum-cloud-repo.git` (větev `main`)
2. Přenes soubory z oddílu [Tajné údaje](#tajné-údaje-k-přenesení).
3. Ověř přístup:
   ```
   ssh -i ~/.ssh/claude_jump debian@78.128.235.70 'kubectl -n argocd get applications | grep radar'
   OS_CLOUD=openstack openstack server list
   ```
4. Do nové session Claude Code vlož:
   > Pokračuj podle `docs/handoff.md` v repu cluster-radar. Cluster je dostupný přes jump server
   > `ssh -i ~/.ssh/claude_jump debian@78.128.235.70` (kubectl, helm a kubeconfig jsou tam).
   > Infra repo je metacentrum-cloud-repo. Nejdřív otestuj `scenarios/measure.py` na S07 a S10.

## Kde to je

| Věc | Hodnota |
|---|---|
| Cluster | MetaCentrum Cloud Brno (e-INFRA, OpenStack `Brno1`), Talos 1.14.6, K8s 1.37.1, 3 CP + 5 workerů |
| Jump server | `debian@78.128.235.70`, privátní 172.16.5.88. Má `kubectl`, `helm`, `talosctl`, kubeconfig v `~/.kube/config`, Talos v `~/talos/_out/` |
| Ingress LB | 78.128.235.166, Envoy Gateway `radar` (ns `envoy-gateway-system`), hosty `radar.gphoenix.eu`, `argo.gphoenix.eu`, `grafana.gphoenix.eu` |
| Infra (ArgoCD app `platform`) | ArgoCD, cert-manager, Envoy Gateway, kps 93.9.0 (release `kps`), Loki + Alloy, Longhorn, Kyverno 3.10.0 (v1.20), Kagent 0.10.0, Tetragon, Cilium 1.20.5 + Hubble Relay |
| Aplikace (ArgoCD app `cluster-radar-root`) | `cluster-radar` (cert-check, hubble-mcp), `cluster-radar-web` (prázdné), `cluster-radar-agent`, `cluster-radar-scenarios` (scn-00…scn-10) |
| Image | `registry.gitlab.com/gh0stph0enix/cluster-radar/<app>:<sha>` a `:main`, staví `.gitlab-ci.yml` na `main`. Registry i repo jsou veřejné. |

## Stav

Funguje (ověřeno 23. 11. na clusteru):
- Všechny ArgoCD aplikace Synced/Healthy. `cluster-radar-root` byl jednorázově aplikován ručně (`kubectl apply -f argocd/root.yaml`).
- cert-check: 3 hosty, 15/15 kontrol pass.
- hubble-mcp, kagent-tools-ro, agent `scrape-investigator` (Haiku) běží. `kagent-tools-ro` nemá `get secrets` ani `create pods/exec`.
- Scénáře S00–S10 se v Prometheu chovají podle spec 30. S08 vygeneruje NetworkPolicy přes Kyverno GeneratingPolicy.
- Agent s Haiku: 11/11 správně (`docs/results/smoke-haiku-2026-11-23.csv`).

Nepushnuté / neověřené:
- Commit `5440811` (`scenarios/measure.py`, `docs/results/`) a tento soubor jsou v lokálním `main` u Jakuba na domácím PC. **Pokud nejsou na GitLabu, je potřeba je pushnout z domácího PC, jinak se ztratí.**
- `scenarios/measure.py` je otestovaný jen lokálně (parsování), na clusteru ještě neběžel.

## Další kroky (v tomto pořadí)

1. **Otestovat `measure.py`** z jump serveru (repo tam není, zkopíruj adresář `scenarios/`):
   ```
   scp -i ~/.ssh/claude_jump -r scenarios debian@78.128.235.70:/tmp/cr/
   ssh -i ~/.ssh/claude_jump debian@78.128.235.70 'cd /tmp/cr && python3 scenarios/measure.py --scenarios S07,S10 --out /tmp/cr/test.csv --raw-dir /tmp/cr/raw'
   ```
   Ověřit hlavně tokeny: jestli `adk_usage_metadata` v historii zpráv dává součet za celý běh, nebo jen poslední volání (porovnat s Anthropic Console).
2. **Měření podle spec 31** (sada `test` = S03, S04, S06, S08, Sonnet, 3 běhy): v `agent/agent.yaml` nastavit `declarative.modelConfig: sonnet`, commit + push, počkat na sync, pak
   `python3 scenarios/measure.py --set test --runs 3 --price-in <USD> --price-out <USD>`. Ceny vzít z aktuálního ceníku Anthropic. Výsledek do `docs/results/measurement.csv`, pak modelConfig zpět na `haiku`. Rozpočet klíče je 100 USD.
3. **DoD spec 40**: sada `dev` se Sonnetem, min. 6/7 správně.
4. **scrape-check** (Jana, spec 30) až bude v repu: `components.scrapeCheck.enabled: true` v `deploy/chart/values.yaml` a odkomentovat `scrape-check` v `agent/agent.yaml`.
5. **Web** (spec 50, nepřiřazeno): po vzniku `apps/web` zapnout ve `values-web.yaml`, vytvořit Secret `cluster-radar/web-basic-auth`.
6. **Infra repo (doporučení)**: health check `argoproj.io/Application` do `argocd-cm` (jinak nefungují sync waves), přesunout `cluster-radar-root` do `platform/apps/`, omezit vestavěný `kagent-tools` (má cluster-admin).

## Na co si dát pozor (zjištěno při nasazení)

- **Do clusteru jen přes Git.** ArgoCD má `selfHeal`, ruční `kubectl apply/patch` vrátí. Postup: změna → commit → push → `kubectl -n argocd annotate application <app> argocd.argoproj.io/refresh=hard --overwrite`.
- Claude na domácím PC neuměl pushovat na GitLab (SSH klíč pro GitLab tam nebyl k dispozici), pushoval Jakub ručně.
- Prometheus Service je `kps-kube-prometheus-stack-prometheus.monitoring:9090` (ne `kps-prometheus`).
- kagent-tools 0.2.1: `--read-only` odebere všechny `k8s_*` nástroje. `PROMETHEUS_URL` z env nečte, agent posílá `prometheus_url` v parametru. `prometheus_targets_tool` vrací celý cluster (4 MB) a je zakázaný.
- Claude 5.x modely odmítají `temperature` v ModelConfig.
- Nedostupný RemoteMCPServer v `agent.yaml` shodí celý běh agenta.
- Kyverno 1.20 nepřijímá `kyverno.io/v1 ClusterPolicy`, používá se `policies.kyverno.io/v1 GeneratingPolicy`.
- podinfo potřebuje `runAsUser: 100` (image má uživatele jménem).
- Agent přes A2A bez port-forwardu: `kubectl create --raw /api/v1/namespaces/kagent/services/kagent-controller:8083/proxy/api/a2a/kagent/scrape-investigator/ -f q.json` (JSON-RPC `message/send`).
- Na jump serveru nepoužívat `pkill -f port-forward` uvnitř `ssh '...'`, zabije i vlastní SSH session.
- Síť: 23.–24. 11. byly MUNI a e-INFRA Brno (147.251.x, 78.128.235.x) z domácí IP 78.80.81.157 nedostupné. Provoz se ztrácel za `nix2-100ge.cesnet.cz`, odjinud to fungovalo. Pokud to bude trvat, nahlásit podpoře e-INFRA.

## Tajné údaje k přenesení

Nic z toho nepatří do Gitu. Přenášej šifrovaně (KeePassXC, šifrovaný disk), ne mailem ani chatem.

| Soubor / údaj | Kde je na domácím PC | K čemu | Nutné? |
|---|---|---|---|
| SSH klíč jump serveru | `C:\Users\Phoenix\.ssh\claude_jump` (+ `.pub`) | `ssh debian@78.128.235.70` | Ano |
| SSH klíč pro GitLab | ten, kterým pushuješ (`~/.ssh/id_ed25519` nebo tvůj agent) | push do obou rep | Ano, pokud pushuješ z ntb |
| OpenStack přihlášení | `C:\Users\Phoenix\.config\openstack\clouds.yaml` (application credential, cloud `openstack`) | `openstack` CLI, Terraform | Ano, pro infra |
| Terraform stav | `metacentrum-cloud-repo\terraform\terraform.tfstate` (+ `.backup`) | Terraform (lokální backend, stav není v Gitu) | Ano, pokud budeš měnit infra Terraformem |
| Terraform proměnné | `metacentrum-cloud-repo\terraform\terraform.tfvars` | Terraform | Ano, s tfstate |
| Talos tajné klíče | `metacentrum-cloud-repo\terraform\talos\` (kopie i na jump serveru `~/talos/_out/`) | správa Talosu | Jen pro Terraform / talosctl z ntb |
| Cloudflare API token | `CF_TOKEN` (není v souboru, předává se `scripts/up.sh`) | cert-manager DNS01 při novém bootstrapu | Jen při přestavbě clusteru |
| Anthropic API klíč | v clusteru jako Secret `kagent/kagent-anthropic` | Kagent | Ne (už je v clusteru), jen při přestavbě |

Kubeconfig ani talosconfig přenášet nemusíš, jsou na jump serveru. Paměť Claude Code (`~/.claude/projects/.../memory/`) se nepřenáší. Fakt o jump serveru je v tomto souboru.

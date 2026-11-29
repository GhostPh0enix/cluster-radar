# Handoff: stav k 29. 11. 2026 a jak pokračovat

Pro novou session (člověk i Claude) na jiném počítači. Doplňuje `docs/nasazeni.md`.
Přehled projektu: kořenový `README.md`. Stav vůči proposalu a úkoly týmu: `docs/tym/2026-11-29-stav-a-zadani.md`.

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
   > Infra repo je metacentrum-cloud-repo. Dodržuj pravidla připojování v `CLAUDE.md`. Úkoly jsou v
   > `docs/tym/2026-11-29-stav-a-zadani.md` (část Jakub). Commity: autor = vlastník části, ostatní Co-authored-by.

## Kde to je

| Věc | Hodnota |
|---|---|
| Cluster | MetaCentrum Cloud Brno (e-INFRA, OpenStack `Brno1`), Talos 1.14.6, K8s 1.37.1, 3 CP + 5 workerů |
| Jump server | `debian@78.128.235.70`, privátní 172.16.5.88. Má `kubectl`, `helm`, `talosctl`, kubeconfig v `~/.kube/config`, Talos v `~/talos/_out/` |
| Ingress LB | 78.128.235.166, Envoy Gateway `radar` (ns `envoy-gateway-system`), hosty `radar.gphoenix.eu`, `argo.gphoenix.eu`, `grafana.gphoenix.eu`, testovací `cc-*.78-128-235-166.sslip.io` |
| Web | https://radar.gphoenix.eu, uživatel `admin`, heslo v Secretu `cluster-radar/web-basic-auth` |
| Infra (ArgoCD app `platform`) | ArgoCD, cert-manager, Envoy Gateway, kps 93.9.0 (release `kps`), Loki + Alloy, Longhorn, Kyverno 3.10.0 (v1.20), Kagent 0.10.0, Tetragon, Cilium 1.20.5 + Hubble Relay |
| Aplikace (ArgoCD app `cluster-radar-root`) | `cluster-radar` (cert-check, hubble-mcp), `cluster-radar-web` (web-backend + HTTPRoute), `cluster-radar-agent`, `cluster-radar-scenarios` (scn-00…scn-10, scn-cert) |
| Image | `registry.gitlab.com/gh0stph0enix/cluster-radar/<app>:<sha>` a `:main`, staví `.gitlab-ci.yml` na `main`. Registry i repo jsou veřejné. |

## Stav

Funguje (ověřeno na clusteru):
- Všechny ArgoCD aplikace Synced. Záměrně ne Healthy: `ingress` (infra) Degraded kvůli listeneru `https-cc-expired`
  (vypršený certifikát, scénář C02) a `cluster-radar-scenarios` Progressing (Ingressy bez ingress controlleru).
  `cluster-radar-root` byl jednorázově aplikován ručně (`kubectl apply -f argocd/root.yaml`).
- **cert-check**: radar, argo, grafana 15/15 pass. Scénáře C00–C07 v `scn-cert` dávají očekávané výsledky (25. 11.).
- **Agent** `scrape-investigator` (Haiku), hubble-mcp, kagent-tools-ro (bez `get secrets` a `create pods/exec`).
- **Měření spec 31**: Sonnet 5.5 na sadě test 12/12, 0 falešných nálezů, 21 s, 0,095 USD na běh (`docs/results/measurement.csv`).
- **Web** (29. 11.): Přehled, Certifikáty, Diagnostika metrik, Testovací scénáře, **Měření agenta** (sada, běhy, CSV), Nastavení.
  Měření z webu ověřeno během S10 s Haiku (správně, 13,5 s, 0,004 USD).
- **Fixtures** `scenarios/fixtures/` (snímek S00–S10 z 29. 11.) pro vývoj scrape-check bez přístupu do clusteru.

Doplněno 29. 11. večer (ověřeno v clusteru):
- scrape-check (Jana) nasazený, web Sběr metrik i agent ho používají. Agent se scrape-check: dev 7/7, test 12/12.
- cert-check CC6 `alert_present` a `targets[]` (Anna). Detekce modelu ve webu ověřena (ukázala Sonnet).
- Modul 3: K1, K2 (NetworkPolicy) a K4 ověřeny. NetworkChaos na Talosu nejde (legacy iptables), K3 vypuštěn.

Nehotové: jen prezentace. Spec 11 (kind) nahrazen fixtures a cloud clusterem.

## Další kroky

Úkoly všech členů týmu a jejich pořadí: `docs/tym/2026-11-29-stav-a-zadani.md`. Jakub (a Claude u něj):
1. ~~Kořenový `README.md`~~ hotovo 29. 11.
2. ~~Aktualizovat tento handoff~~ hotovo 29. 11.
3. Podklady pro prezentaci (výsledky měření, demo přes Testovací scénáře, slepá místa C02, K4).
4. Web: stránka „Kontrola sběru metrik“ (seznam služeb → SC1–SC8), nejdřív v demo režimu na fixtures.
5. Modul 3 (spec 60), jen pokud zbude čas.
6. Průběžně: MR kolegů, nasazení, měření a ladění v clusteru (kolegové přístup nemají).
7. Infra repo (doporučení): health check `argoproj.io/Application` do `argocd-cm`, přesunout `cluster-radar-root`
   do `platform/apps/`, omezit vestavěný `kagent-tools` (má cluster-admin).

Spouštění `measure.py` z jump serveru (jinak stačí web, Testovací scénáře → Měření agenta):
```
tar cf - scenarios | ssh -i ~/.ssh/claude_jump debian@78.128.235.70 'rm -rf /tmp/cr && mkdir -p /tmp/cr && tar xf - -C /tmp/cr && cd /tmp/cr && python3 scenarios/measure.py --scenarios S07,S10 --out /tmp/cr/test.csv --raw-dir /tmp/cr/raw; cat /tmp/cr/test.csv'
```

## Na co si dát pozor (zjištěno při nasazení)

- **Do clusteru jen přes Git.** ArgoCD má `selfHeal`, ruční `kubectl apply/patch` vrátí. Postup: změna → commit → push → `kubectl -n argocd annotate application <app> argocd.argoproj.io/refresh=hard --overwrite`.
- Claude na domácím PC neuměl pushovat na GitLab (SSH klíč pro GitLab tam nebyl k dispozici), pushoval Jakub ručně.
- Prometheus Service je `kps-kube-prometheus-stack-prometheus.monitoring:9090` (ne `kps-prometheus`).
- kagent-tools 0.2.1: `--read-only` odebere všechny `k8s_*` nástroje. `PROMETHEUS_URL` z env nečte, agent posílá `prometheus_url` v parametru. `prometheus_targets_tool` vrací celý cluster (4 MB) a je zakázaný.
- Claude 5.x modely odmítají `temperature` v ModelConfig.
- Nedostupný RemoteMCPServer v `agent.yaml` shodí celý běh agenta.
- Kyverno 1.20 nepřijímá `kyverno.io/v1 ClusterPolicy`, používá se `policies.kyverno.io/v1 GeneratingPolicy`.
- podinfo potřebuje `runAsUser: 100` (image má uživatele jménem).
- **Nový build s tagem `main`** se do podu dostane jen při změně pod template nebo smazáním podu (`kubectl -n cluster-radar delete pod -l app.kubernetes.io/name=web-backend`), Deployment se sám nezmění.
- Cert scénáře: certifikáty generuje Job `cert-generator` (ArgoCD hook **Sync**, wave 1) při každém syncu. PostSync nejde: ArgoCD čeká na health Ingressů, které bez controlleru nikdy nejsou Healthy. Zaseknutý sync: `kubectl -n argocd patch application cluster-radar-scenarios --type merge -p '{"status":{"operationState":{"phase":"Terminating"}}}'`.
- Envoy Gateway vypršený certifikát odmítne (listener ResolvedRefs=False, host nefunguje). Proto u C02 selže i TLS a HTTP.
- Hosty `*.78-128-235-166.sslip.io` se přeloží veřejně na IP ingress LB. `*.gphoenix.eu` mimo existující záznamy vede na Cloudflare (wildcard proxy), ne do clusteru.
- Web DB (SQLite na PVC) se při startu sama doplní o nové sloupce a tabulky (`MIGRATIONS` v `db.py`).
- Agent přes A2A bez port-forwardu: `kubectl create --raw /api/v1/namespaces/kagent/services/kagent-controller:8083/proxy/api/a2a/kagent/scrape-investigator/ -f q.json` (JSON-RPC `message/send`).
- Na jump serveru nepoužívat `pkill -f port-forward` uvnitř `ssh '...'`, zabije i vlastní SSH session.
- Síť: 23.–24. 11. byly MUNI a e-INFRA Brno (147.251.x, 78.128.235.x) z domácí IP 78.80.81.157 nedostupné (provoz se ztrácel za `nix2-100ge.cesnet.cz`), přes VPN to jde. Nejspíš blokace IP anti-DDoS ochranou po opakovaných spojeních. **Pravidla pro připojování jsou v `CLAUDE.md`: minimum spojení, žádné retry smyčky.**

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

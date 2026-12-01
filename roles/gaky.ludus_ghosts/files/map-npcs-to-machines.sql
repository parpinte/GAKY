-- Link each GAKY NPC to the machine its persona auto-logs-in to, so the Timeline v2
-- workflow can resolve a target machine for the NPC it picks. Matches the NPC by email
-- (<sam>@gaky.eu) to the workstation's autologon persona. Only machines that have already
-- registered with GHOSTS (clients checked in) get linked; re-run after all clients are up.
-- Idempotent.
UPDATE npcs n SET machineid = m.id
FROM (VALUES
 ('hq-ws-it01','mwebb'),('hq-ws-fin01','mchen'),('hq-ws-hr01','goconnor'),
 ('hq-ws-soc01','dcohen'),('hq-ws-dev01','apetrov'),('hq-ws-exec01','r.beckers'),
 ('mfg-ws-ops01','a.jelassi'),('mob-ws-erp01','d.ricci'),('mob-ws-board01','c.rizzo'),
 ('mob-ws-ops01','r.galli'),('mob-ws-legacy01','g.longo'),
 ('gaky-dev-1','ikacem'),('gaky-dev-2','psharma')
) AS map(mname, sam)
JOIN machines m ON lower(m.name)=lower(map.mname)
WHERE lower(n.npcprofile->>'email') = lower(map.sam || '@gaky.eu');

-- Keep npcProfile.workstation.name in sync with the LINKED machine, so the Timeline v2
-- workflow's OS detection (workstation name contains 'dev-' => linux, else windows) is
-- correct. Without this, import-ad-npcs.py's coarse per-dept workstation ('GK-dev-1' for
-- ALL Dev users) mis-flags apetrov (actually on the Windows box hq-ws-dev01) as Linux, so
-- their emails get sent via Thunderbird (Linux handler) which isn't on Windows.
UPDATE npcs
SET npcprofile = jsonb_set(npcprofile, '{workstation,name}', to_jsonb(m.name))
FROM machines m
WHERE npcs.machineid = m.id AND npcs.machineid IS NOT NULL;

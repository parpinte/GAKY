#!/usr/bin/env python3
import json

CRED={"openAiApi":{"id":"anRMY36kfjCiGwSJ","name":"OpenAI account"}}

pick_code = r'''
// find the external-world GHOSTS machine (registers as hostname gaky-extworld)
// pick the MOST-RECENTLY-REPORTED gaky-extworld machine (the GHOSTS client sometimes re-registers
// under a new id, leaving stale duplicates; always target the live one by lastReportedUtc).
const machines=$('Get Machines').all().map(i=>i.json);
const exts=machines.filter(m=>/extworld/i.test((m.name||m.host||'')))
  .sort((a,b)=>String(b.lastReportedUtc||'').localeCompare(String(a.lastReportedUtc||'')));
if(!exts.length){ return []; }         // box/client not up yet -> do nothing this tick
const machineId=exts[0].id;
const now=new Date(); const h=now.getHours(); const wd=now.getDay(); const weekend=(wd===0||wd===6);
let pr; if(weekend){pr=0.10;} else if(h>=8&&h<18){pr=1.0;} else if((h>=6&&h<8)||(h>=18&&h<21)){pr=0.35;} else {pr=0.08;}
if(Math.random()>pr){ return []; }   // business-hours shaping: quiet nights + weekends

// roster mirrors the GHOSTS external NPCs (gaky.ludus_extworld/files/external_personas.json);
// desc+style carry each persona's CHARACTER so the LLM writes in-voice. Keep in sync with the NPCs.
const ROSTER=[
 {domain:'nordic-oak.se',company:'Nordic Oak AB',type:'customer',local:'erik.lindqvist',name:'Erik Lindqvist',ip:'81.228.0.10',desc:'Procurement manager at Nordic Oak AB, a Swedish oak-furniture dealer and repeat GAKY customer placing recurring desk/chair orders.',style:'Formal, concise Nordic business style; references order numbers and lead times.'},
 {domain:'nordic-oak.se',company:'Nordic Oak AB',type:'customer',local:'sofia.berg',name:'Sofia Berg',ip:'81.228.0.10',desc:'Account coordinator at Nordic Oak AB handling order logistics and invoice queries.',style:'Friendly, detail-oriented, polite follow-ups.'},
 {domain:'brussels-interiors.be',company:'Brussels Interiors SPRL',type:'customer',local:'marie.dubois',name:'Marie Dubois',ip:'91.176.0.10',desc:'Senior project buyer at Brussels Interiors (Belgian office fit-out firm) sourcing GAKY furniture for client projects.',style:'Bilingual FR/NL, warm but precise; ties orders to named projects and deadlines.'},
 {domain:'lazio-forniture.it',company:'Lazio Forniture Srl',type:'dealer',local:'giulia.ricci',name:'Giulia Ricci',ip:'79.0.0.10',desc:'Showroom manager at Lazio Forniture, the Rome dealer for GAKY\'s Mobilia brand.',style:'Warm Italian business tone; chases catalogue lead times and restock quotes.'},
 {domain:'lazio-forniture.it',company:'Lazio Forniture Srl',type:'dealer',local:'marco.bruno',name:'Marco Bruno',ip:'79.0.0.10',desc:'Junior salesperson at Lazio Forniture following up quotes and stock.',style:'Eager, sometimes informal; short follow-ups.'},
 {domain:'deskpro-supplies.de',company:'DeskPro Supplies GmbH',type:'supplier',local:'hans.weber',name:'Hans Weber',ip:'212.185.1.10',desc:'Key account manager at DeskPro Supplies (German desk-component supplier) handling GAKY\'s supply contract.',style:'Precise, formal German style; invoices and price lists, references contract terms.'},
 {domain:'deskpro-supplies.de',company:'DeskPro Supplies GmbH',type:'supplier',local:'lena.fischer',name:'Lena Fischer',ip:'212.185.1.10',desc:'Logistics coordinator at DeskPro Supplies sending delivery notes and scheduling shipments.',style:'Scheduling-focused; delivery-note numbers and dates.'},
 {domain:'timberline-wood.fi',company:'Timberline Wood Oy',type:'supplier',local:'aino.makinen',name:'Aino Makinen',ip:'91.152.0.10',desc:'Export manager at Timberline Wood supplying certified raw timber to GAKY\'s Tunisian plant.',style:'Concise; references lot numbers, FSC certs and shipping schedules.'},
 {domain:'talentbridge-hr.eu',company:'TalentBridge Recruitment',type:'recruiter',local:'claire.moreau',name:'Claire Moreau',ip:'84.80.0.10',desc:'Senior recruiter at TalentBridge sending candidate CVs and arranging interviews for GAKY HR.',style:'Persuasive, follow-up heavy; proposes interview slots.'},
 {domain:'talentbridge-hr.eu',company:'TalentBridge Recruitment',type:'recruiter',local:'david.okonkwo',name:'David Okonkwo',ip:'84.80.0.10',desc:'Talent sourcer at TalentBridge pitching finance and developer candidates to GAKY HR.',style:'Upbeat, proactive; short candidate pitches.'},
 {domain:'fiduciaire-ledoux.be',company:'Fiduciaire Ledoux',type:'finance',local:'philippe.ledoux',name:'Philippe Ledoux',ip:'91.176.0.11',desc:'Partner at Fiduciaire Ledoux, GAKY\'s external accountant, handling statements, VAT and year-end.',style:'Formal, deadline-driven French; references invoice and VAT numbers.'},
 {domain:'fiduciaire-ledoux.be',company:'Fiduciaire Ledoux',type:'finance',local:'anne.laurent',name:'Anne Laurent',ip:'91.176.0.11',desc:'Bookkeeper at Fiduciaire Ledoux doing invoice reconciliation and payment reminders.',style:'Methodical; itemized reconciliation queries.'},
 {domain:'meridian-logistics.eu',company:'Meridian Logistics',type:'logistics',local:'stefan.novak',name:'Stefan Novak',ip:'84.80.0.11',desc:'Freight coordinator at Meridian Logistics arranging shipments/ETAs between Belgium and the Tunisian plant.',style:'Terse, urgent; shipment numbers and tight timeframes.'},
 {domain:'meridian-logistics.eu',company:'Meridian Logistics',type:'logistics',local:'paula.costa',name:'Paula Costa',ip:'84.80.0.11',desc:'Customs broker at Meridian Logistics handling certificates of origin and clearance for GAKY\'s Tunisia shipments.',style:'Precise; chases missing customs documents before deadlines.'}
];
const TYPE_REC={
 customer:['mwebb','jberg','irossi','snguyen'],
 dealer:['mwebb','irossi','a.jelassi'],
 supplier:['nbensalah','lmoreau','rmansour','ochaabane'],
 recruiter:['hfischer','goconnor','fzahra'],
 finance:['nbensalah','lmoreau','rmansour','irossi'],
 logistics:['mwebb','ochaabane','abelhaj']
};
const REC_NAME={mwebb:'Marcus Webb',jberg:'Jonas Berg',irossi:'Isabella Rossi',snguyen:'Sophie Nguyen','a.jelassi':'Amine Jelassi',nbensalah:'Nadia Ben Salah',lmoreau:'Lucas Moreau',rmansour:'Rania Mansour',ochaabane:'Omar Chaabane',hfischer:'Hannah Fischer',goconnor:'Grace OConnor',fzahra:'Fatima Zahra',abelhaj:'Ahmed Belhaj'};
const TOPICS={
 customer:['a new order for oak desks','the delivery date for our last order','a quote for 20 ergonomic chairs','product availability in the Mobilia range','adjusting quantities on our open order'],
 dealer:['a showroom restock order','a bulk quote for the Lazio showroom','lead times for the new catalogue','a dealer margin question'],
 supplier:['this month\'s invoice','a delivery note for the last shipment','a price update for Q1 2026','a stock availability confirmation'],
 recruiter:['two candidate CVs for your open role','scheduling interviews next week','a shortlist for the finance position','availability for a screening call'],
 finance:['the October account statement','a VAT reconciliation question','a payment reminder for invoice 2026-1142','year-end closing documents'],
 logistics:['the shipment ETA for order 2026-558','customs documents for the Tunisia route','a delivery confirmation','a reschedule of tomorrow\'s pickup']
};
// temperament per external contact (mirrors set-npc-personalities.py CURATED). Colours the tone.
const PERS={
 'erik.lindqvist':'formal and reserved; proper salutations, precise',
 'sofia.berg':'warm and approachable; polite and courteous',
 'marie.dubois':'meticulous and pedantic; cites exact figures, dates and references',
 'giulia.ricci':'cheerful and chatty; a little friendly small talk before business',
 'marco.bruno':'pushy and over-persistent; repeats the ask and chases again, mildly nagging',
 'hans.weber':'blunt and curt; very short, no pleasantries, straight to the point',
 'lena.fischer':'formal and reserved; precise, no slang',
 'aino.makinen':'meticulous and pedantic; exact lot numbers, certs and dates',
 'claire.moreau':'pushy and over-persistent; follows up relentlessly ("as per my last email")',
 'david.okonkwo':'cheerful and upbeat; friendly and proactive',
 'philippe.ledoux':'meticulous and pedantic; exact invoice/VAT references and deadlines',
 'anne.laurent':'anxious and worried; over-explains and asks for confirmation',
 'stefan.novak':'blunt and curt; terse, time-pressured',
 'paula.costa':'impatient and irritable; terse and visibly frustrated, pushes hard when documents are late'
};
const rnd=(a)=>a[Math.floor(Math.random()*a.length)];
const c=rnd(ROSTER);
const recs=TYPE_REC[c.type]||['mwebb'];
const rl=rnd(recs);
const topic=rnd(TOPICS[c.type]||['a business matter']);
return [{json:{machineId, company:c.company, ctype:c.type, fromAddr:c.local+'@'+c.domain, fromName:c.name, toAddr:rl+'@gaky.eu', recipient_name:(REC_NAME[rl]||rl), topic, persona_desc:c.desc, persona_style:c.style, persona_temperament:(PERS[c.local]||'professional and even-tempered'), sourceIp:(c.ip||'-'), inReplyTo:'-'}}];
'''.strip()

build_code = r'''
const p=$('Pick Exchange').first().json;
const raw=($json.text||'').trim();
let subject='', body=raw;
const mm=raw.match(/^\s*subject\s*:\s*(.+)$/im);
if(mm){ subject=mm[1].trim(); body=raw.replace(/^\s*subject\s*:.*(?:\r?\n)+/im,'').trim(); }
if(!subject) subject=(p.topic||'Business enquiry');
if(!body) body='Hello,\n\nFollowing up on '+(p.topic||'our last exchange')+'.\n\nBest regards,\n'+p.fromName+'\n'+p.company;
const b64=(s)=>Buffer.from(String(s),'utf8').toString('base64');
const sip=(p.sourceIp&&p.sourceIp!=='')?p.sourceIp:'-';
const irt=(p.inReplyTo&&p.inReplyTo!=='')?p.inReplyTo:'-';
const cmd="python3 /opt/gaky/ext-sendmail.py '"+p.fromAddr+"' '"+b64(p.fromName)+"' '"+p.toAddr+"' '"+b64(subject)+"' '"+b64(body)+"' '"+sip+"' '"+irt+"'";
const update={id:'00000000-0000-0000-0000-000000000000',status:'Run',timeLineHandlers:[{handlerType:'Bash',initial:'',utcTimeOn:'00:00:00',utcTimeOff:'24:00:00',handlerArgs:{},loop:false,timeLineEvents:[{command:cmd,commandArgs:[],delayAfter:0,delayBefore:0}]}]};
return [{json:{machineId:p.machineId, summary:'[ExtMail] '+p.company+' ('+p.fromAddr+') -> '+p.toAddr+' : '+subject, requestBody:{machineId:p.machineId,type:'TimelinePartial',status:'Active',update}}}];
'''.strip()

llm_msg = ("=You are {{ $json.fromName }} at {{ $json.company }}, an external {{ $json.ctype }} company that does business "
"with GAKY (a Belgian office-furniture firm; Italian branch Mobilia; manufacturing plant in Tunisia).\n"
"Your role & character: {{ $json.persona_desc }}\n"
"Your writing style: {{ $json.persona_style }}\n"
"Your temperament RIGHT NOW: {{ $json.persona_temperament }} — let it clearly colour the tone (greeting, urgency, politeness, how hard you push).\n"
"Write a SHORT, realistic business email FROM you TO {{ $json.recipient_name }} at GAKY about {{ $json.topic }}, IN THAT CHARACTER, STYLE AND TEMPERAMENT.\n"
"Reply in EXACTLY this format: the FIRST line must be 'Subject: <a concise subject under 70 characters, no quotes, no markdown>', "
"then a blank line, then 2 to 5 sentences of plain-text body. Invent plausible concrete details (order numbers, dates in 2026, "
"quantities, EUR amounts) where natural. End with your name and company ({{ $json.company }}). No markdown, no 'Subject:' repeated in the body.")

def node(name, ntype, tv, params, pos, creds=None):
    n={"parameters":params,"id":name.replace(' ','_'),"name":name,"type":ntype,"typeVersion":tv,"position":pos}
    if creds: n["credentials"]=creds
    return n

nodes=[
 node("Manual Trigger","n8n-nodes-base.manualTrigger",1,{},[-600,-40]),
 node("Schedule Trigger","n8n-nodes-base.scheduleTrigger",1.2,{"rule":{"interval":[{"field":"minutes","minutesInterval":8}]}},[-600,120]),
 node("Get Machines","n8n-nodes-base.httpRequest",4.2,{"url":"http://ghosts-api:5000/api/machines","options":{}},[-380,40]),
 node("Pick Exchange","n8n-nodes-base.code",2,{"jsCode":pick_code},[-160,40]),
 node("LLM Draft Ext","@n8n/n8n-nodes-langchain.chainLlm",1.9,{"promptType":"define","text":"Draft the email.","messages":{"messageValues":[{"message":llm_msg}]},"batching":{}},[80,40]),
 node("Model Ext","@n8n/n8n-nodes-langchain.lmChatOpenAi",1.3,{"model":{"__rl":True,"value":"gemma4:26b","mode":"list","cachedResultName":"gemma4:26b"},"responsesApiEnabled":False,"options":{"temperature":0.8}},[80,220],CRED),
 node("Build Ext Email","n8n-nodes-base.code",2,{"jsCode":build_code},[320,40]),
 node("POST Timeline","n8n-nodes-base.httpRequest",4.2,{"method":"POST","url":"http://ghosts-api:5000/api/timelines","sendBody":True,"specifyBody":"json","jsonBody":"={{ JSON.stringify($json.requestBody) }}","options":{}},[560,40]),
]
connections={
 "Manual Trigger":{"main":[[{"node":"Get Machines","type":"main","index":0}]]},
 "Schedule Trigger":{"main":[[{"node":"Get Machines","type":"main","index":0}]]},
 "Get Machines":{"main":[[{"node":"Pick Exchange","type":"main","index":0}]]},
 "Pick Exchange":{"main":[[{"node":"LLM Draft Ext","type":"main","index":0}]]},
 "Model Ext":{"ai_languageModel":[[{"node":"LLM Draft Ext","type":"ai_languageModel","index":0}]]},
 "LLM Draft Ext":{"main":[[{"node":"Build Ext Email","type":"main","index":0}]]},
 "Build Ext Email":{"main":[[{"node":"POST Timeline","type":"main","index":0}]]},
}
wf={"id":"EXTWORLDsim01","name":"External World (companies <-> GAKY)","nodes":nodes,"connections":connections,
    "active":False,"settings":{"executionOrder":"v1"},"meta":{}}
json.dump([wf], open('extworld_wf.json','w'), ensure_ascii=False, indent=1)
print("wrote extworld_wf.json with", len(nodes), "nodes")

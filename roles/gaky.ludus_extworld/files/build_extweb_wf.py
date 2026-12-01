#!/usr/bin/env python3
import json

pick_code = r'''
// pick the live gaky-extworld machine (most recently reported) and a random external CUSTOMER,
// then push a GHOSTS Bash timeline that runs a full shopping session on web.gaky.eu.
const machines=$('Get Machines').all().map(i=>i.json);
const exts=machines.filter(m=>/extworld/i.test((m.name||m.host||'')))
  .sort((a,b)=>String(b.lastReportedUtc||'').localeCompare(String(a.lastReportedUtc||'')));
if(!exts.length){ return []; }
const machineId=exts[0].id;
const now=new Date(); const h=now.getHours(); const wd=now.getDay(); const weekend=(wd===0||wd===6);
let pr; if(weekend){pr=0.10;} else if(h>=8&&h<18){pr=1.0;} else if((h>=6&&h<8)||(h>=18&&h<21)){pr=0.35;} else {pr=0.08;}
if(Math.random()>pr){ return []; }   // business-hours shaping: quiet nights + weekends

// shopper pool: B2B dealer/customer contacts (also NPCs) + individual retail customers (website-only)
const SHOPPERS=[
 {name:'Erik Lindqvist',email:'erik.lindqvist@nordic-oak.se'},
 {name:'Sofia Berg',email:'sofia.berg@nordic-oak.se'},
 {name:'Marie Dubois',email:'marie.dubois@brussels-interiors.be'},
 {name:'Giulia Ricci',email:'giulia.ricci@lazio-forniture.it'},
 {name:'Marco Bruno',email:'marco.bruno@lazio-forniture.it'},
 {name:'Thomas Claes',email:'t.claes@outlook.com'},
 {name:'Lena Vermeulen',email:'lena.vermeulen@gmail.com'},
 {name:'Paolo Greco',email:'paolo.greco@proton.me'},
 {name:'Ingrid Nilsson',email:'ingrid.nilsson@telia.se'},
 {name:'Karl Schmidt',email:'k.schmidt@web.de'},
 {name:'Fatima Zaoui',email:'fatima.zaoui@gmail.com'},
 {name:'Diederik Jansen',email:'d.jansen@ziggo.nl'},
 {name:'Chloe Martin',email:'chloe.martin@orange.fr'},
 {name:'Office Supplies Direct',email:'orders@officesuppliesdirect.co.uk'}
];
const s=SHOPPERS[Math.floor(Math.random()*SHOPPERS.length)];
const nm=s.name.replace(/'/g,''); const em=s.email.replace(/'/g,'');
const VNETS=['81.2.69','212.185.1','90.0.0','84.80.0','79.0.0','81.228.0','91.176.0','91.152.0','105.0.0','197.210.0','41.226.1','72.21.1','24.0.0'];
const vip=VNETS[Math.floor(Math.random()*VNETS.length)]+'.'+(20+Math.floor(Math.random()*80));
const cmd="python3 /opt/gaky/gaky-shop.py '"+nm+"' '"+em+"' '"+vip+"'";
const update={id:'00000000-0000-0000-0000-000000000000',status:'Run',timeLineHandlers:[{handlerType:'Bash',initial:'',utcTimeOn:'00:00:00',utcTimeOff:'24:00:00',handlerArgs:{},loop:false,timeLineEvents:[{command:cmd,commandArgs:[],delayAfter:0,delayBefore:0}]}]};
return [{json:{machineId, summary:'[ExtShop] '+s.name+' ('+vip+') shopping on web.gaky.eu', requestBody:{machineId,type:'TimelinePartial',status:'Active',update}}}];
'''.strip()

def node(name, ntype, tv, params, pos):
    return {"parameters":params,"id":name.replace(' ','_'),"name":name,"type":ntype,"typeVersion":tv,"position":pos}

nodes=[
 node("Manual Trigger","n8n-nodes-base.manualTrigger",1,{},[-500,-40]),
 node("Schedule Trigger","n8n-nodes-base.scheduleTrigger",1.2,{"rule":{"interval":[{"field":"minutes","minutesInterval":10}]}},[-500,120]),
 node("Get Machines","n8n-nodes-base.httpRequest",4.2,{"url":"http://ghosts-api:5000/api/machines","options":{}},[-280,40]),
 node("Pick Shopper","n8n-nodes-base.code",2,{"jsCode":pick_code},[-40,40]),
 node("POST Timeline","n8n-nodes-base.httpRequest",4.2,{"method":"POST","url":"http://ghosts-api:5000/api/timelines","sendBody":True,"specifyBody":"json","jsonBody":"={{ JSON.stringify($json.requestBody) }}","options":{}},[220,40]),
]
connections={
 "Manual Trigger":{"main":[[{"node":"Get Machines","type":"main","index":0}]]},
 "Schedule Trigger":{"main":[[{"node":"Get Machines","type":"main","index":0}]]},
 "Get Machines":{"main":[[{"node":"Pick Shopper","type":"main","index":0}]]},
 "Pick Shopper":{"main":[[{"node":"POST Timeline","type":"main","index":0}]]},
}
wf={"id":"EXTWEBsim01","name":"External Web Shoppers (customers on web.gaky.eu)","nodes":nodes,
    "connections":connections,"active":False,"settings":{"executionOrder":"v1"},"meta":{}}
json.dump([wf], open('extweb_wf.json','w'), ensure_ascii=False, indent=1)
print("wrote extweb_wf.json with", len(nodes), "nodes")

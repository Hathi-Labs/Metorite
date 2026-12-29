"""Builds index.html, the management briefing. Run: python build.py"""
import pathlib
import re

here = pathlib.Path(__file__).resolve().parent
logo = (here.parents[2] / "brand" / "aroh-logo.svg").read_text(encoding="utf-8")
logo = re.sub(r"<\?xml.*?\?>", "", logo)

def node(x, y, t, a, c):
    return (f'<g><rect x="{x}" y="{y}" width="260" height="104" rx="16" class="n {c}"/>'
            f'<text x="{x+130}" y="{y+48}" class="nt">{t}</text><text x="{x+130}" y="{y+82}" class="na">{a}</text></g>')

def edge(x1, y1, x2, y2, label, lx, ly, anchor="middle"):
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" class="e" marker-end="url(#ah)"/>'
            f'<text x="{lx}" y="{ly}" class="el" text-anchor="{anchor}">{label}</text>')

X, Y = [4, 424, 844], [4, 254, 504]
graph = '<svg viewBox="0 0 1110 612" role="img" aria-label="Map of a company: suppliers, orders, parts, products and customers with their links"><defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto"><path d="M0 0 10 5 0 10z" class="ahp"/></marker></defs>'
graph += edge(264,56,418,56,"receives",336,36)+edge(684,56,838,56,"brings",756,36)
graph += edge(974,108,974,248,"goes into",958,186,"end")
graph += edge(844,306,690,306,"is built by",772,284)+edge(424,306,270,306,"fills",352,284)
graph += edge(134,358,134,498,"belongs to",150,436,"start")
graph += edge(424,556,270,556,"is billed to",352,534)+edge(974,504,974,364,"is about",958,442,"end")
graph += node(X[0],Y[0],"Supplier","Purchasing","c1")+node(X[1],Y[0],"Purchase order","Purchasing","c1")+node(X[2],Y[0],"Part","Stores","c2")
graph += node(X[0],Y[1],"Customer order","Sales","c3")+node(X[1],Y[1],"Work order","Production","c4")+node(X[2],Y[1],"Product","Design","c5")
graph += node(X[0],Y[2],"Customer","Sales","c3")+node(X[1],Y[2],"Invoice","Accounts","c6")+node(X[2],Y[2],"Service ticket","Service","c7")
graph += '</svg>'

S = []
def slide(html, notes, cls=""):
    S.append((html, notes, cls))

slide(f'''<div class="logo">{logo}</div>
<h1>Aroh learns how a company works, and speaks up before a problem grows</h1>
<p class="sub">The company model and proactive intelligence</p>
<p class="foot">Management briefing · 29 December 2026 · This is the plan. Slide 12 shows what exists today.</p>''',
"Two ideas in this talk. First, the company model: Aroh's picture of how a company works. Technical people call it an ontology. Second, what that picture makes possible: Aroh tells the right person about a risk or an opportunity before they ask.", "title")

slide('''<h2>Each system knows one fact. No system sees the risk.</h2>
<div class="silos">
<div><h3>Purchasing</h3><p>The motor delivery is 9 days late.</p></div>
<div><h3>Stores</h3><p>12 motors are left.</p></div>
<div><h3>Production</h3><p>The next build needs 40 motors.</p></div>
<div><h3>Sales</h3><p>We promised to ship on 14&nbsp;January.</p></div>
</div>
<p class="big">Put together, they say: <b>we will miss a promise to a customer.</b><br>Today a person must notice that, and call the others.</p>
<p class="ex">Example figures</p>''',
"This is a normal week in a manufacturing company. Everyone did their job, and every fact is recorded. But the risk is only visible when you join four facts from four places. Today that depends on somebody noticing.")

slide(f'''<h2>The company model is one map of how the company works</h2>
<div class="two g"><div class="txt">
<p class="lead">It records four things:</p>
<dl><dt>What the company tracks</dt><dd>Suppliers, parts, orders, customers</dd>
<dt>How those things connect</dt><dd>This part goes into that product</dd>
<dt>The rules people follow</dt><dd>Who approves a large purchase</dd>
<dt>Who looks after each area</dt><dd>The person to ask, and to tell</dd></dl>
<p class="note">Specialists call this an <b>ontology</b>. The records stay in the systems you have.</p>
</div><div class="graph">{graph}</div></div>''',
"Read the map as sentences. A supplier receives a purchase order. The purchase order brings a part. The part goes into a product. The product is built by a work order, which fills a customer order. Aroh does not copy all the records into a new database. It holds the map, and reads the records where they live.")

slide('''<h2>Aroh drafts the map, your people correct it, then Aroh watches</h2>
<ol class="steps">
<li><h3>Connect</h3><p>Link the books, the CRM, mail and the other systems.</p></li>
<li><h3>Draft</h3><p>Aroh drafts the map from your data and an industry template.</p></li>
<li><h3>Teach</h3><p>The person who runs each area answers a few short questions.</p></li>
<li><h3>Approve</h3><p>A named person approves each part. Nothing changes in silence.</p></li>
<li><h3>Watch</h3><p>Aroh follows the links, and tells the right person what it finds.</p></li>
</ol>
<p class="big">When the company changes, Aroh sees it in the data and asks, so the map keeps up.</p>''',
"The important point is that nobody starts from a blank page. Aroh brings a draft. People are much better at correcting a draft than at describing their work from nothing. And because Aroh re-reads the data each week, it can ask when something no longer fits.")

slide('''<h2>The people who do the work teach it, a few minutes at a time</h2>
<div class="two"><div class="card q">
<p class="who">Question for the head of purchasing</p>
<p class="qq">How long does this supplier usually take to deliver motors?</p>
<p><b>Why Aroh asks:</b> it will warn you when an order is at risk of being late.</p>
<p><b>What the data shows:</b> the last 41 orders took 18 to 25 days.</p>
<div class="btns"><span class="b p">18 to 25 days is right</span><span class="b">Change it</span><span class="b">Not sure, ask Ravi</span><span class="b">Skip</span></div>
</div><div class="txt">
<ul class="plain">
<li><b>At most 8 questions in a session.</b> A person can stop and return later.</li>
<li><b>Each question shows its reason</b> and Aroh's best guess from the data.</li>
<li><b>When people and data disagree,</b> Aroh shows both, and a person decides.</li>
<li><b>No question rates a person.</b> It asks how work flows.</li>
</ul></div></div>
<p class="ex">Example screen and figures</p>''',
"This is what makes our approach different. Large vendors build this kind of model from data, from reports or with consultants. In our research we found no large vendor that builds it by interviewing the people who do the work. Two young companies interview people, but they produce reports and process maps, not a working model.")

slide('''<h2>Each role gets answers that used to need three phone calls</h2>
<table><thead><tr><th>Role</th><th>What they can ask</th><th>What changes for them</th></tr></thead><tbody>
<tr><td>Owner</td><td>Which risks can cost us the most this week?</td><td>Sees the whole company, not one report at a time</td></tr>
<tr><td>Sales</td><td>Which of my orders will ship late?</td><td>Calls the customer before the customer calls</td></tr>
<tr><td>Purchasing</td><td>Which late deliveries hold up customer orders?</td><td>Chases the ones that matter first</td></tr>
<tr><td>Stores</td><td>What runs out before the next delivery?</td><td>Orders before the shelf is empty</td></tr>
<tr><td>Service</td><td>Which product version gets the most complaints?</td><td>Fixes the cause, not only the ticket</td></tr>
<tr><td>Finance</td><td>Who owes us money and is about to buy again?</td><td>Collects at the right moment. Starts with the admin who connected the books</td></tr>
</tbody></table>''',
"Pick the row that fits the person in the room. The common thread: each question crosses at least two departments, so no single system can answer it today.")

slide('''<h2>One late delivery becomes one clear warning</h2>
<ol class="chain">
<li><span>Supplier</span><b>Delivery 9 days late</b></li>
<li><span>Stores</span><b>12 motors left</b></li>
<li><span>Production</span><b>Build needs 40</b></li>
<li><span>Sales</span><b>Order promised 14 Jan</b></li>
<li class="end"><span>Customer</span><b>Meridian Labs</b></li>
</ol>
<div class="finding"><p class="who">To the person who owns the Meridian order</p>
<p class="qq">The Meridian order will probably miss 14&nbsp;January. The motors are 9&nbsp;days late.</p>
<p>Aroh shows each step behind this warning, so you can check it. <b>You decide what to do.</b></p></div>
<p class="big">One message for one cause, to the person who can act. It is not five alerts to everyone.</p>
<p class="ex">Example figures and names</p>''',
"This is the same example as the start, now joined. Aroh walks the map from the supplier to the customer. If the late delivery touches three customer orders, each order owner gets one message about their own order. Aroh shows the proof, and the person decides. This warning comes in the sixth stage of the plan.")

slide('''<h2>The warning finds the person, and it does not get lost</h2>
<div class="screens">
<figure><div class="phone"><p class="clock">9:12</p><div class="push"><b>Aroh</b><p>The Meridian order will probably miss 14 January</p></div></div><figcaption><b>A notification</b> when it cannot wait</figcaption></figure>
<div class="arr">→</div>
<figure><div class="pane"><h4>My Day · Needs you</h4><div class="it on"><b>Meridian order at risk</b><p>Motors 9 days late</p></div><div class="it"><b>Approve a purchase</b><p>Asked by Ravi</p></div><div class="it"><b>Reply to Kaveri Motors</b><p>Draft ready</p></div></div><figcaption><b>My Day</b> keeps it until it is done</figcaption></figure>
<div class="arr">→</div>
<figure><div class="pane chat"><h4>Meridian order at risk</h4><p class="m">The motors come 9 days late. We have 12 and need 40.</p><p class="m me">Can we split the delivery?</p><p class="m">The 12 in stock can cover the first units. Here is the order, with the supplier's date.</p><div class="btns"><span class="b p">Open the order</span></div></div><figcaption><b>A chat</b> about this one item</figcaption></figure>
</div>
<p class="big">Miss the notification or close the chat, and the item still waits in My Day.</p>
<p class="ex">Example screens. We build this path first. Warnings like this one come in a later stage.</p>''',
"Most alert systems fail here: you miss the message and it is gone. In Aroh the item has one home, My Day. The notification and the chat are two doors to it. Open it tomorrow, and the same conversation continues.")

slide('''<h2>The first ten things Aroh will watch for in a manufacturer</h2>
<div class="ten"><div><h3 class="r">Risks</h3><ul>
<li>A late supplier holds up customer orders</li><li>Stock runs out before the next delivery</li><li>A good customer is slipping away</li><li>One supplier is the only source of a key part</li><li>One product version causes more complaints</li><li>A design change touches open orders</li><li>Costs rise while quoted prices stay the same</li></ul></div>
<div><h3 class="o">Opportunities</h3><ul>
<li>A customer is due to order again</li><li>A warranty or service contract is about to end</li><li>A customer's machine is ready for an upgrade</li></ul>
<p class="note">Companies can add their own. Any question that a person asks often can become something that Aroh watches.</p></div></div>''',
"We build the slipping customer first. It joins three weak signs: an overdue invoice, open service tickets and a deal that went quiet. Each sign alone means little. Together they are worth a phone call.")

slide('''<h2>The goal: a company that sees what is coming</h2>
<div class="lev">
<div class="l1"><h3>It answers</h3><p class="qq">“Which orders need the part that is short?”</p><p>One answer across departments, and it shows how it got there.</p></div>
<div class="l2"><h3>It warns</h3><p class="qq">“This late delivery puts two customer orders at risk.”</p><p>It speaks first, to the person who can act, and it shows the proof.</p></div>
<div class="l3"><h3>It forecasts</h3><p class="qq">“At this rate, motors run out in 11 days. Delivery takes 20.”</p><p>Each forecast shows how often forecasts of its kind were right.</p></div>
</div>
<p class="big">Aroh always says how sure it is: a known fact, a pattern, or a forecast.</p>
<p class="ex">Example figures</p>''',
"This is the long-term picture. First it answers questions across departments. Then it warns without being asked. Last, it forecasts. A new kind of forecast runs silently for four weeks first. It goes live only when it was right often enough. Our proposed bar is 70 percent.")

slide('''<h2>People stay in control</h2>
<div class="trust">
<div><h3>A person approves the map</h3><p>Aroh proposes. A named person approves each part.</p></div>
<div><h3>A person sends the message</h3><p>Nothing goes to a customer or supplier until someone approves it.</p></div>
<div><h3>You see only what you may see</h3><p>A warning goes only to a person who can open its records. At first, only the admin who connected the books sees figures from them.</p></div>
<div><h3>Each company stays separate</h3><p>What Aroh learns in one company never reaches another.</p></div>
<div><h3>It does not nag</h3><p>Three interruptions a day, with quiet hours. Only one urgent item and your own reminders can add to that.</p></div>
<div><h3>It learns what is useful</h3><p>People mark a warning as useful or not. Aroh proposes to stop the ones nobody uses.</p></div>
</div>''',
"If somebody asks about AI making decisions: it does not. It prepares, and people decide. If somebody asks about privacy: a warning never shows a person a record that they could not open themselves.")

slide('''<h2>We build it in stages, and each stage ends in something you can use</h2>
<ol class="road">
<li class="now"><h3>Nothing gets lost</h3><p>Open items follow you between chats, My Day and your phone</p></li>
<li><h3>First joined warning</h3><p>“This customer is slipping away”</p></li>
<li><h3>See your company</h3><p>Aroh drafts the map, and you approve it</p></li>
<li><h3>Teach it</h3><p>Each area holder answers short questions</p></li>
<li><h3>Ask across</h3><p>One answer from several departments</p></li>
<li><h3>Be warned</h3><p>Risks reach the right person</p></li>
<li><h3>Keep up, then forecast</h3><p>The map follows change. Forecasts earn trust</p></li>
</ol>
<div class="state"><p><b>Where we are today:</b> the plan is approved, and building has started on the first stage. The company model itself is not built yet.</p>
<p><b>Two limits to know:</b> the first industry template is for manufacturers. And each warning works only when the data that it needs is connected.</p></div>''',
"Be direct about this. This is a plan with work just started, not a finished product. We have not estimated dates yet. Service and distribution companies need their own template, which comes later. And a warning about late suppliers cannot work if purchase orders live on paper.")

slide('''<h2>What we need from you</h2>
<div class="asks">
<div><h3>A name for each area</h3><p>Sales, purchasing, stores, production, design, service and finance. This person teaches Aroh and approves that area. Finance starts with the admin who connected the books.</p></div>
<div><h3>Access to the systems</h3><p>The books, the CRM, and the places where purchase orders, stock and parts lists live today.</p></div>
<div><h3>Your first three questions</h3><p>The questions that you wish the company could answer today. They become the test that the system must pass.</p></div>
<div><h3>The next industry</h3><p>Manufacturers come first. Which should follow: distribution or service companies?</p></div>
</div>
<p class="big">Our pilot is Fracktal Works. We prove each stage there first.</p>''',
"End on the ask. The names matter most, because the people who run each area teach the system. If you get only one thing from this meeting, get the names.")

CSS = """
:root{--ink:#14231a;--mut:#53645a;--line:#d5dfd7;--soft:#f0f5f0;--g:#2f6a2b;--g2:#4c9b48;--sky:#dff1f5;--warm:#a4480f}
*{box-sizing:border-box;margin:0}html,body{height:100%;background:#0e1711;overflow:hidden}
body{font-family:"Segoe UI Variable Display","Segoe UI",system-ui,-apple-system,sans-serif;color:var(--ink)}
#stage{position:absolute;left:50%;top:50%;width:1920px;height:1080px;transform-origin:0 0}
section{position:absolute;inset:0;background:#fff;padding:92px 110px 80px;display:none;flex-direction:column;font-size:32px;line-height:1.38}
section.on{display:flex}
h1{font-size:92px;line-height:1.08;font-weight:650;letter-spacing:-.022em;max-width:1400px;text-wrap:balance}
h2{font-size:62px;line-height:1.12;font-weight:650;letter-spacing:-.018em;margin-bottom:56px;text-wrap:balance}
h3{font-size:36px;line-height:1.2;font-weight:650}h4{font-size:26px;font-weight:650;margin-bottom:18px}
.title{justify-content:center;background:linear-gradient(115deg,#fff 52%,#e9f5ea 78%,#d9eff4)}
.logo svg{width:150px;height:150px;margin-bottom:44px;display:block}.sub{font-size:42px;color:var(--mut);margin-top:36px}.foot{margin-top:120px;font-size:28px;color:var(--mut)}
.big{font-size:38px;line-height:1.36;margin-top:auto;max-width:1560px}.ex{font-size:24px;color:var(--mut);margin-top:18px}
.silos{display:grid;grid-template-columns:repeat(4,1fr);gap:28px}.silos div{background:var(--soft);border-radius:20px;padding:40px 36px 56px}.silos h3{color:var(--g);margin-bottom:26px}.silos p{font-size:40px;line-height:1.24}
.silos~.big{font-size:46px;margin-top:88px;margin-bottom:auto}
.two{display:grid;grid-template-columns:1fr 1fr;gap:80px;align-items:center;flex:1;min-height:0}.two.g{grid-template-columns:540px 1fr;gap:56px}
.lead{margin-bottom:26px}dt{font-weight:650}dd{color:var(--mut);margin-bottom:22px}.note{font-size:28px;color:var(--mut);margin-top:26px}
.graph svg{width:100%;display:block}.n{stroke-width:2}.nt{font-size:30px;font-weight:650;text-anchor:middle;fill:var(--ink)}.na{font-size:23px;text-anchor:middle;fill:#43544a}.el{font-size:24px;fill:var(--mut)}.e{stroke:#6d8174;stroke-width:3}.ahp{fill:#6d8174}
.c1{fill:#e2f0dd;stroke:#8dbb82}.c2{fill:#fdf0d9;stroke:#dcb468}.c3{fill:#dceff4;stroke:#7fbccb}.c4{fill:#e9e6f7;stroke:#a79fd3}.c5{fill:#fbe5e0;stroke:#dfa091}.c6{fill:#ecedef;stroke:#a6aeb5}.c7{fill:#dcf1e8;stroke:#7dbfa3}
.steps{list-style:none;padding:0;display:grid;grid-template-columns:repeat(5,1fr);gap:24px;counter-reset:s;margin-top:20px}.steps li{counter-increment:s;background:var(--soft);border-radius:20px;padding:36px 30px 48px}.steps li:last-child{background:#dcedd8}.steps li:before{content:counter(s);display:grid;place-items:center;width:64px;height:64px;border-radius:50%;background:var(--g);color:#fff;font-weight:650;font-size:32px;margin-bottom:34px}.steps h3{font-size:42px;margin-bottom:16px}
.steps~.big{max-width:none;margin-top:80px;margin-bottom:auto;font-size:42px}
.card{background:#fff;border:2px solid var(--line);border-radius:26px;padding:48px;box-shadow:0 18px 50px rgba(20,50,25,.09)}.who{font-size:27px;color:var(--g);font-weight:600;margin-bottom:14px}.qq{font-size:42px;line-height:1.24;font-weight:600;margin-bottom:28px}.card p+p{margin-top:0}.card p{margin-bottom:22px}
.btns{display:flex;flex-wrap:wrap;gap:14px;margin-top:20px}.b{border:2px solid var(--line);border-radius:12px;padding:10px 22px;font-size:26px;font-weight:600}.b.p{background:var(--g);border-color:var(--g);color:#fff}
.plain{list-style:none;padding:0}.plain li{margin-bottom:34px;font-size:35px}
table{width:100%;border-collapse:collapse;font-size:33px}th{text-align:left;font-size:27px;color:var(--mut);font-weight:600;padding:0 24px 16px 0}td{border-top:2px solid var(--line);padding:25px 24px 25px 0;vertical-align:top}td:first-child{font-weight:650;color:var(--g);width:230px}td:nth-child(2){width:760px}
.chain{list-style:none;padding:0;display:grid;grid-template-columns:repeat(5,1fr);gap:52px;margin-bottom:48px}.chain li{position:relative;background:var(--soft);border-radius:18px;padding:26px 24px}.chain li+li:before{content:"→";position:absolute;left:-47px;top:50%;transform:translateY(-50%);font-size:42px;color:var(--mut)}.chain span{display:block;font-size:26px;color:var(--mut);margin-bottom:6px}.chain b{font-size:32px;line-height:1.2;display:block}.chain .end{background:#fbe5d8}
.finding{border:3px solid var(--g2);border-radius:26px;padding:38px 46px}.finding .qq{margin-bottom:16px;font-size:42px}
.screens{display:flex;align-items:stretch;justify-content:space-between;gap:18px}.screens figure{display:flex;flex-direction:column;flex:1}.screens figure:first-child{flex:.62}figcaption{margin-top:20px;font-size:30px}.arr{align-self:center;font-size:52px;color:var(--mut);padding-bottom:60px}
.phone,.pane{height:520px;border-radius:26px;padding:30px;font-size:27px;line-height:1.3}.phone{background:linear-gradient(170deg,#24532a,#5fa8a8);border:10px solid #17231b;border-radius:48px;color:#fff}.clock{font-size:76px;font-weight:300;text-align:center;margin:26px 0 40px}.push{background:#fff;color:var(--ink);border-radius:20px;padding:20px 22px}.push b{color:var(--g)}
.pane{border:2px solid var(--line);background:#fff}.it{border:2px solid var(--line);border-radius:14px;padding:16px 20px;margin-bottom:14px}.it p{color:var(--mut)}.it.on{border-color:var(--g2);background:#eef6ec}
.m{background:var(--soft);border-radius:16px;padding:14px 20px;margin-bottom:14px;width:88%}.m.me{margin-left:auto;background:var(--sky);width:auto;max-width:80%;display:table}
.ten{display:grid;grid-template-columns:1.12fr 1fr;gap:80px}.ten h3{font-size:44px;margin-bottom:22px}.r{color:var(--warm)}.o{color:var(--g)}.ten ul{list-style:none;padding:0}.ten li{border-top:2px solid var(--line);padding:19px 0;font-size:35px}.ten .note{font-size:32px;margin-top:64px;background:var(--soft);border-radius:18px;padding:32px 36px;color:var(--ink)}
.lev{display:grid;grid-template-columns:repeat(3,1fr);gap:28px;align-items:end;height:560px}.lev>div{border-radius:22px;padding:42px 38px}.lev h3{font-size:50px;margin-bottom:22px}.lev .qq{font-size:36px}.l1{background:#eef5ec;height:440px}.l2{background:#d6ead2;height:500px}.l3{background:#25582a;color:#fff;height:560px}.lev p:last-child{font-size:35px}
.trust,.asks{display:grid;gap:52px 72px}.trust{grid-template-columns:repeat(3,1fr);margin-top:24px}.trust>div{border-top:4px solid var(--g2);padding-top:26px}.trust h3{font-size:40px;margin-bottom:14px}.trust p{font-size:33px}
.asks{grid-template-columns:1fr 1fr;gap:36px}.asks>div{background:var(--soft);border-radius:22px;padding:42px 44px}.asks h3{font-size:42px;margin-bottom:14px}.asks p{font-size:33px}
.road{list-style:none;padding:0;display:grid;grid-template-columns:repeat(7,1fr);gap:14px}.road li{background:var(--soft);border-radius:16px;padding:28px 22px;min-height:350px}.road h3{font-size:33px;margin-bottom:16px}.road p{font-size:27px;line-height:1.32}.road .now{background:var(--g);color:#fff}.road .now:before{content:"Now";display:inline-block;background:#fff;color:var(--g);font-size:24px;font-weight:650;border-radius:8px;padding:2px 14px;margin-bottom:14px}
.state{margin-top:56px;display:grid;grid-template-columns:1fr 1fr;gap:72px;font-size:35px}
.pg{position:absolute;right:110px;bottom:34px;font-size:22px;color:var(--mut)}
#notes{position:fixed;left:0;right:0;bottom:0;background:#0e1711f2;color:#f2f7f2;font-size:20px;line-height:1.5;padding:20px 32px;display:none;max-height:34vh;overflow:auto}#notes.on{display:block}
#nav{position:fixed;right:14px;top:12px;display:flex;gap:6px;opacity:0;transition:opacity .2s}body:hover #nav,#nav:focus-within{opacity:.92}#nav button{font:600 14px system-ui;border:0;border-radius:8px;padding:8px 12px;background:#14231ad9;color:#fff;cursor:pointer}#nav button:focus-visible{outline:3px solid #7ccce4}
@media print{@page{size:1920px 1080px;margin:0}html,body{height:auto;overflow:visible;background:#fff}#stage{position:static;transform:none!important;height:auto}section{display:flex!important;position:relative;width:1920px;height:1080px;break-after:page;-webkit-print-color-adjust:exact;print-color-adjust:exact}#nav,#notes{display:none!important}}
"""
JS = """
const s=[...document.querySelectorAll('section')],st=document.getElementById('stage'),nt=document.getElementById('notes');let i=0;
function fit(){const h=innerHeight,k=Math.min(innerWidth/1920,h/1080);st.style.transform=`scale(${k}) translate(-50%,-50%)`}
function go(n){i=Math.max(0,Math.min(s.length-1,n));s.forEach((e,j)=>e.classList.toggle('on',j===i));nt.textContent=s[i].dataset.notes;history.replaceState(null,'','#'+(i+1))}
function notes(){nt.classList.toggle('on')}function full(){document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen()}
addEventListener('keydown',e=>{const k=e.key;if(e.target.tagName==='BUTTON'&&(k===' '||k==='Enter'))return;if(['ArrowRight','PageDown',' ','ArrowDown'].includes(k)){e.preventDefault();go(i+1)}else if(['ArrowLeft','PageUp','ArrowUp'].includes(k)){e.preventDefault();go(i-1)}else if(k==='Home')go(0);else if(k==='End')go(s.length-1);else if(k==='n'||k==='N')notes();else if(k==='f'||k==='F')full()});
let x0;addEventListener('touchstart',e=>x0=e.touches[0].clientX);addEventListener('touchend',e=>{const d=e.changedTouches[0].clientX-x0;if(Math.abs(d)>50)go(i+(d<0?1:-1))});
addEventListener('resize',fit);addEventListener('hashchange',()=>go((+location.hash.slice(1)||1)-1));fit();go((+location.hash.slice(1)||1)-1);
"""
esc = lambda t: t.replace("&","&amp;").replace('"',"&quot;")
body = "".join(f'<section class="{c}" data-notes="{esc(n)}">{h}' + (f'<p class="pg">{k}</p>' if k > 1 else "") + "</section>" for k,(h,n,c) in enumerate(S,1))
(here/"index.html").write_text(f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>How Aroh learns a company, and speaks up first</title><style>{CSS}</style></head><body><div id="stage">{body}</div><div id="notes"></div><div id="nav"><button onclick="go(i-1)">Back</button><button onclick="go(i+1)">Next</button><button onclick="notes()">Notes (N)</button><button onclick="full()">Full screen (F)</button></div><script>{JS}</script></body></html>''', encoding="utf-8")
print(len(S), "slides")

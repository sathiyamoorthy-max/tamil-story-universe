// Shared library UI. Only the independent website receives checkout options in /web/session.
function planDuration(days) {
  return days ? days+(language==='ta'?' நாட்கள்':' days') : (language==='ta'?'ஆயுள் முழுவதும்':'Lifetime');
}
const lengthByPlan={weekly:7,monthly:30,yearly:365,lifetime:0};
const orderStates={
  needs_proof:['திருத்திய சான்றை அனுப்பவும்','Please submit corrected proof'],
  awaiting_proof:['கட்டணச் சான்று தேவை','Awaiting proof'],
  submitted:['வங்கி வரவு சரிபார்ப்பில் உள்ளது','Awaiting bank review'],
  bank_checked:['உரிமையாளர் ஒப்புதல் நிலுவையில் உள்ளது','Awaiting owner approval'],
  held:['கூடுதல் சரிபார்ப்பு தேவை','On hold'],
  rejected:['சான்று நிராகரிக்கப்பட்டது','Rejected'],
  expired:['ஆர்டர் காலாவதியானது','Order expired'],
  closed:['ஆர்டர் முடிக்கப்பட்டது','Order closed'],
  active:['கட்டணம் அங்கீகரிக்கப்பட்டது','Approved'],
  refunded:['பணம் திருப்பி அளிக்கப்பட்டது','Refund recorded']
};
const reviewReasons={
  unclear:['படம் தெளிவாக இல்லை','Unreadable receipt'],
  no_credit:['வங்கியில் வரவு இல்லை','Credit missing'],
  wrong_amount:['தொகை மாறுபடுகிறது','Amount mismatch'],
  reference_mismatch:['பரிவர்த்தனை எண் பொருந்தவில்லை','Reference mismatch'],
  duplicate:['ஏற்கெனவே பயன்படுத்தப்பட்ட சான்று','Duplicate evidence']
};
function localText(ta,en){return language==='ta'?ta:en}
function announce(text) {
  status.textContent=text;
  status.scrollIntoView({block:'nearest'});
}
function openPane(...nodes) {
  extra.replaceChildren(...nodes);
  extra.scrollIntoView({block:'start'});
}
function webOffers(card,story) {
  const pending=accountData.orders.find(o=>o.story===story.id &&
    ['awaiting_proof','needs_proof','submitted','bank_checked','held','pending','verified','creating','open'].includes(o.state));
  if(pending) {
    card.append(button(localText('ஆர்டர் நிலை','Order status'),()=>showPlans(pending.id)));
    return;
  }
  for(const offer of story.packages||[]) {
    const label=planDuration(lengthByPlan[offer.plan])+' · ₹'+offer.rupees;
    if(accountData.checkout)card.append(button('Razorpay · '+label,()=>webCheckout(story,offer)));
    if(accountData.manual_upi)card.append(button('UPI QR · '+label,async event=>{
      if(!confirm(story.title+' · '+label+'\n'+localText('வங்கி வரவை இருவர் உறுதிசெய்ததும் கதை திறக்கும். தொடரவா?',
        'Access follows two independent bank checks. Continue?')))return;
      event.currentTarget.disabled=true;
      try{
        const order=await post('/web/upi',{story:story.id,plan:offer.plan,rupees:offer.rupees});
        setTab('account');
        await showPlans(order.id);
      }catch(e){announce(e.message);await showPlans()}
    }));
  }
}
function addProofForm(card,o) {
  const path='/web/upi/'+o.id;
  const stamp=t=>new Date(t*1000).toLocaleString();
  if(o.vpa) {
    const box=el('section',''),img=document.createElement('img');
    img.alt='UPI QR · ₹'+o.amount/100;
    img.className='qr';img.src=path+'/qr';
    box.append(el('h4',localText('1. QR குறியீட்டை ஸ்கேன் செய்யுங்கள்','1. Scan the QR code')),
      img,el('strong',o.payee+' · '+o.vpa),
      el('p',localText('பெறுநர் பெயர், தொகையைச் சரிபார்க்கவும். ஒருமுறை மட்டும் செலுத்தவும்.',
        'Check the recipient and amount. Pay once only.')),
      el('small',localText('செலுத்த வேண்டிய நேரம் வரை · ','Pay by · ')+stamp(o.pay_until)));
    card.append(box);
    const expire=()=>box.replaceChildren(el('p',localText('QR காலாவதியானது. பணம் அனுப்ப வேண்டாம்.','QR expired. Do not pay.')));
    img.onerror=expire;
    setTimeout(expire,Math.max(0,o.pay_until*1000-Date.now()));
  }else card.append(el('p',localText('இப்போது பணம் செலுத்த வேண்டாம். ஏற்கெனவே செலுத்தியிருந்தால் சான்றைச் சேர்க்கவும்.',
    'Do not pay now. If already paid, submit your proof.')));
  const form=el('form',''),[u,utr]=labelledField(localText('12 இலக்க UTR எண்','12-digit UTR')),
        [s,file]=labelledField(localText('கட்டணப் படம் · PNG / JPEG · 2 MB','Screenshot · PNG / JPEG · 2 MB'));
  utr.inputMode='numeric';utr.pattern='[0-9]{12}';utr.required=true;utr.maxLength=12;
  file.type='file';file.accept='image/png,image/jpeg';file.required=true;
  const send=el('button',localText('சான்றை அனுப்பவும்','Submit proof')),note=el('p','');
  send.type='submit';note.setAttribute('role','status');
  form.append(el('h4',localText('2. கட்டணச் சான்று','2. Payment proof')),
    el('small',localText('தொகை, பெறுநர், வரவு எண் மற்றும் ஆர்டர் குறிப்பைக் காட்டவும். இருப்பு, PIN, OTP போன்றவற்றைப் பகிர வேண்டாம்.',
      'Show amount, payee, UTR and order reference. Hide balances and never share a PIN or OTP.')),
    el('small',localText('சமர்ப்பிக்க வேண்டிய நேரம் வரை · ','Submit by · ')+stamp(o.submit_until)),u,s,note,send);
  form.onsubmit=async e=>{
    e.preventDefault();
    const image=file.files[0];
    if(!image || image.size>2097152){note.textContent=localText('2 MB வரை மட்டும்','2 MB maximum');return}
    send.disabled=true;
    try{
      await api(path+'/proof',{method:'POST',headers:{'X-Story-Action':'library','X-Order-UTR':utr.value},body:image});
      await showPlans(o.id);
    }catch{
      note.textContent=localText('UTR, படம், ஆர்டர் நிலையைச் சரிபார்க்கவும். மீண்டும் பணம் செலுத்த வேண்டாம்.',
        'Check UTR, image and order status. Do not pay again.');
      send.disabled=false;
    }
  };
  card.append(form);
}
async function showPlans(focusId){
  try {
    [accountData,stories]=await Promise.all([api('/web/session'),api('/api/stories')]);
    render();
    openPane(el('h3',localText('என் சந்தாக்கள்','My subscriptions')),
      button(localText('புதுப்பிக்க','Refresh'),()=>showPlans()));
    for(const p of accountData.plans)extra.append(el('p',p.title+' · '+(p.expires?new Date(p.expires*1000).toLocaleString():planDuration(0))));
    if(!accountData.plans.length)extra.append(el('p',localText('செயலில் உள்ள சந்தாக்கள் இல்லை.','No active subscriptions.')));
    extra.append(el('h3',localText('இணையதளக் கட்டணங்கள்','Website orders')));
    for(const o of accountData.orders){
      const card=el('article',''),label=orderStates[o.state];
      card.append(el('h3',o.title+' · ₹'+o.amount/100),
        el('strong',label?localText(...label):o.state),
        el('small',planDuration(o.days)+' · '+new Date(o.created*1000).toLocaleString()),
        el('small',o.id+(o.utr_tail?' · UTR …'+o.utr_tail:'')));
      if(o.reason)card.append(el('p',localText(...reviewReasons[o.reason])));
      if(['awaiting_proof','needs_proof'].includes(o.state))addProofForm(card,o);
      if(['submitted','bank_checked','held','rejected','expired'].includes(o.state))
        card.append(el('p',localText('மீண்டும் செலுத்த வேண்டாம். உதவிக்கு ஆர்டர் எண்ணைப் பயன்படுத்தவும்.',
          'Do not pay again. Use your order ID for support.')));
      if(o.state==='active')card.append(button(localText('கதையைத் திறக்க','Open story'),()=>{
        setTab('search');q.value=o.title;render();window.scrollTo(0,0);
      }));
      extra.append(card);
      if(o.id===focusId)card.scrollIntoView({block:'start'});
    }
  }catch(e){announce(e.message)}
}

async function reviewUpi(group='review',pageNumber=0){
  const url='/api/admin/upi';
  try{
    const r=await api(url+'?group='+group+'&page='+pageNumber);
    openPane(el('h3','Website · UPI reviews'),button('Back',verifyWebOrders),
      button('Review queue',()=>reviewUpi()),button('Approved orders',()=>reviewUpi('active')),
      button('Closed orders',()=>reviewUpi('closed')),
      el('p','Check the receiving bank statement independently. A screenshot alone cannot confirm payment.'));
    if(!r.orders.length)extra.append(el('p','No orders in this queue.'));
    for(const o of r.orders) {
      const card=el('article',''),path=url+'/'+o.id,notice=el('p','');
      notice.setAttribute('role','status');
      card.append(el('h3',o.title+' · ₹'+o.amount/100),
        el('strong',orderStates[o.state]?.[1]||o.state),
        el('small',o.id+' · User '+o.user_id+' · '+planDuration(o.days)),
        el('small',new Date((o.submitted||o.created)*1000).toLocaleString()),
        el('p',o.payee+' · '+o.vpa),el('p','Claimed UTR · '+(o.utr||'—')));
      if(o.reason)card.append(el('p',reviewReasons[o.reason][1]));
      if(o.admin)card.append(el('small','Verified by '+o.admin));
      async function decide(data) {
        try{await post(path,data);await reviewUpi(group,pageNumber)}
        catch(e){notice.textContent=e.message}
      }
      const owner=r.role==='owner';
      if(owner&&['held','submitted','bank_checked','expired'].includes(o.state)){
        for(const reason of ['unclear','reference_mismatch'])card.append(button(
          reason==='unclear'?'Request a clearer image':'Request corrected reference',()=>{
          if(confirm('Request new proof and clear previous approvals? No second payment.'))
            decide({operation:'request_proof',reason});
        }));
      }
      if(group==='review'&&o.state!=='needs_proof'){
        const picture=el('div','');
        card.append(button('View screenshot',async e=>{
          const view=e.currentTarget;view.disabled=true;
          try{
            const res=await fetch(path+'/proof',{method:'POST',headers:{'Content-Type':'application/json','X-Story-Action':'library'},body:'{}'});
            if(!res.ok)throw Error('Proof unavailable');
            const img=document.createElement('img');
            img.alt='Customer transfer screenshot';img.className='proof';
            const src=URL.createObjectURL(await res.blob());
            img.onload=img.onerror=()=>URL.revokeObjectURL(src);
            img.src=src;
            picture.replaceChildren(img,button('Hide screenshot',()=>{picture.replaceChildren();view.disabled=false}));
          }catch(e){view.disabled=false;notice.textContent=e.message}
        }),picture);
        if(o.state==='held' && owner)card.append(button('Return for fresh review',()=>decide({operation:'reopen'})));
        const reasons=document.createElement('select');
        reasons.setAttribute('aria-label','Reason');reasons.add(new Option('Select reason',''));
        for(const [key,labels] of Object.entries(reviewReasons))reasons.add(new Option(labels[1],key));
        card.append(reasons);
        for(const operation of (owner?['hold','reject']:['hold'])) {
          if(o.state==='held'&&operation==='hold')continue;
          card.append(button(operation==='hold'?'Hold':'Reject',()=>{
            if(!reasons.value){notice.textContent='Choose a reason.';return}
            if(confirm(operation+' this order?'))decide({operation,reason:reasons.value});
          }));
        }
      }
      const operation=owner&&o.state==='bank_checked'?'approve':!owner&&o.state==='submitted'?'verify':owner&&o.state==='active'?'refund':null;
      if(operation){
        const refund=operation==='refund',form=el('form','');
        const [u,utr]=labelledField(refund?'Bank refund UTR':'Bank credit UTR'),
              [a,amount]=labelledField('Bank amount in INR'),[k,key]=labelledField('Bank order reference'),
              [c,check]=labelledField(refund?'Full refund already confirmed at the bank':'I checked the screenshot and independently matched the bank credit, payee and order');
        amount.type='number';amount.min=1;amount.step=1;
        utr.inputMode='numeric';utr.pattern='[0-9]{12}';check.type='checkbox';
        for(const f of [amount,utr,key,check])f.required=true;
        const submit=el('button',refund?'Record completed refund':owner?'Approve and activate':'Verify bank credit');
        submit.type='submit';
        form.append(u,a,k,c,submit);
        form.onsubmit=async e=>{
          e.preventDefault();
          if(!confirm(submit.textContent+' · ₹'+o.amount/100+'?'))return;
          submit.disabled=true;
          await decide({operation,[refund?'refund_reference':'utr']:utr.value,paise:Number(amount.value)*100,
            reference:key.value.trim(),confirmed:check.checked});
          submit.disabled=false;
        };
        card.append(form);
      }
      card.append(notice);extra.append(card);
    }
    if(pageNumber>0)extra.append(button('Previous orders',()=>reviewUpi(group,pageNumber-1)));
    if(r.more)extra.append(button('Next orders',()=>reviewUpi(group,pageNumber+1)));
  }catch(e){announce(e.message)}
}

function revenuePanel(r) {
  const panel=el('article',''),goal=document.createElement('progress');
  goal.max=r.goal;goal.value=r.approved_inr;goal.setAttribute('aria-label','Monthly INR target');
  panel.append(el('h3','Website revenue · INR'),goal,
    el('p',Math.floor(100*r.approved_inr/r.goal)+'% of target · ₹'+Math.max(0,r.goal-r.approved_inr)+' remaining'),
    el('small','India calendar days · approved orders excluding recorded refunds. Check settlement separately.'));
  const grid=el('div','');grid.className='revenue';
  for(const p of r.periods){
    const box=el('div','');
    box.append(el('small',p.period),el('strong','₹'+p.inr.toLocaleString('en-IN')),el('small',p.orders+' orders · '+p.customers+' buyers'));
    grid.append(box);
  }
  panel.append(grid,el('h4','UPI · '+(r.upi.enabled?'enabled':'paused or unconfigured')),
    el('p',r.upi.orders+' approved this month · ₹'+r.upi.inr+' UPI · ₹'+(r.approved_inr-r.upi.inr)+' hosted'),
    el('p',r.upi.submitted+' to check · '+r.upi.verified+' awaiting owner · '+r.upi.held+' held · '+r.upi.corrections+' corrections · '+r.upi.overdue+' over 24h'),
    button('Review UPI orders',()=>reviewUpi()),button('Hosted payments',verifyWebOrders));
  if(r.top_sales.length)panel.append(el('h4','Top stories this month'));
  for(const item of r.top_sales)panel.append(el('p',item.title+' · '+item.orders+' orders · ₹'+item.inr));
  return panel;
}

async function reviewPrices(){
  try{
    const rows=await api('/api/owner/prices');
    openPane(el('h3','Price proposals'),button('Back',()=>openOwner()));
    if(!rows.length)extra.append(el('p','No pending prices.'));
    for(const r of rows){
      const card=el('article','');
      card.append(el('h3',r.title+' · '+r.plan),el('small','Submitted by '+r.proposer),
        el('p',r.old_inr?'Current · ₹'+r.old_inr+' · '+r.old_stars+' Stars':'New plan'),
        el('strong','Proposed · ₹'+r.rupees+' · '+r.stars+' Stars'));
      for(const approve of [true,false])card.append(button(approve?'Publish price':'Reject price',async()=>{
        if(!confirm((approve?'Publish':'Reject')+' the new price?'))return;
        try{await post('/api/owner/prices',{id:r.id,approve});await reviewPrices()}
        catch(e){announce(e.message)}
      }));
      extra.append(card);
    }
  }catch(e){announce(e.message)}
}
function priceEditor(owner){
  const [storyLabel,story]=labelledField('Series','select'),[planLabel,plan]=labelledField('Plan','select'),
        [priceLabel,price]=labelledField('Website price in INR'),[starsLabel,stars]=labelledField('Telegram Stars');
  for(const s of stories)story.add(new Option(s.title,s.id));
  for(const key of Object.keys(lengthByPlan))plan.add(new Option(key,key));
  price.type=stars.type='number';
  openPane(el('h3','Series pricing'),storyLabel,planLabel,priceLabel,starsLabel,
    button(owner?'Publish price':'Propose price',async()=>{
      if(!confirm(story.selectedOptions[0].textContent+' · '+plan.value+' · ₹'+price.value+' · '+stars.value+' Stars?'))return;
      try{
        const result=await post('/api/admin/package',{story_id:story.value,plan:plan.value,rupees:Number(price.value),stars:Number(stars.value)});
        announce(result.state==='proposed'?'Sent for owner approval':'Published');
      }catch(e){announce(e.message)}
    }));
}

async function ownerPromotions(){
  const path='/api/owner/promotions';
  try{
    const current=await api(path);
    const title=id=>stories.find(s=>s.id===id)?.title||id;
    const [series,story]=labelledField('Story','select'),[duration,days]=labelledField('Access days','input','1');
    days.type='number';days.min=1;days.max=365;
    for(const s of stories.filter(s=>s.licensed&&(s.audio_count||s.video_count)))story.add(new Option(s.title,s.id));
    openPane(el('h3','Trials and gifts'),button('Back',()=>openOwner()),series,duration,
      el('p','One trial per account and story, 1–7 days. Gifts grant 1–365 days to the first person who redeems the code within seven days. No automatic billing.'));
    const output=el('article','');output.hidden=true;
    async function change(data){
      try{
        const result=await post(path,data);
        if(result.code){
          output.hidden=false;
          output.replaceChildren(el('strong','Copy this code now. It is shown once.'),el('p',result.code),
            el('small','Gift ID · '+result.id),button('Hide and refresh',ownerPromotions));
        }else await ownerPromotions();
      }catch(e){announce(e.message)}
    }
    for(const [op,enabled,label] of [['trial',current.trial_enabled,'Offer trial'],['gift',current.gift_enabled,'Create gift']]){
      const action=button(label,()=>{
        if(output.hidden&&confirm(label+' · '+title(story.value)+' · '+days.value+' days?'))
          change({operation:op,story:story.value,days:Number(days.value)});
      });
      action.disabled=!enabled||!story.value;
      extra.append(action);
      if(!enabled)extra.append(el('small',label+' disabled on server.'));
    }
    extra.append(output,el('h4','Trial offers'));
    for(const [id,n] of Object.entries(current.trials))extra.append(el('p',title(id)+' · '+n+' days'),
      button('Stop offering',()=>change({operation:'trial',story:id,days:0})));
    extra.append(el('h4','Unclaimed gifts'));
    for(const gift of current.gifts)extra.append(
      el('p',title(gift.story_id)+' · '+gift.id+' · '+gift.days+' days · use by '+new Date(gift.expires*1000).toLocaleString()),
      button('Cancel gift',()=>{if(confirm('Cancel this unclaimed gift?'))change({operation:'cancel_gift',id:gift.id})}));
  }catch(e){announce(e.message)}
}

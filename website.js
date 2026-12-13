const byId=id=>document.getElementById(id);
const auth=byId('auth'),email=byId('email'),code=byId('code'),message=byId('message');
let purpose,challenge;
async function send(path,data){
  const r=await fetch(path,{method:'POST',headers:{'X-Story-Action':'library','Content-Type':'application/json'},body:JSON.stringify(data)});
  if(!r.ok)throw Error('Verification failed');
  return r.json();
}
byId('logout')?.addEventListener('click',async()=>{await send('/web/logout',{});location.replace('/')});
for(const control of document.querySelectorAll('[data-auth]'))control.onclick=()=>{
  purpose=control.dataset.auth;
  byId('heading').textContent=purpose==='register'?'புதிய கணக்கு':'உள்நுழைய';
  challenge=null;email.disabled=false;code.value='';code.hidden=true;code.required=false;message.textContent='';auth.showModal();
};
byId('close').onclick=()=>auth.close();
byId('verify').onsubmit=async e=>{
  e.preventDefault();
  const button=e.submitter;
  button.disabled=true;
  try{
    if(!challenge){
      const result=await send('/api/email/'+purpose+'/start',{email:email.value});
      challenge=result.challenge;email.disabled=true;code.hidden=false;code.required=true;code.focus();
      message.textContent='மின்னஞ்சலில் வந்த குறியீட்டை உள்ளிடுங்கள். இது 10 நிமிடங்களுக்கு செல்லும்.';
    }else{
      await send('/api/email/'+purpose+'/finish',{challenge,code:code.value});
      location.replace('/web/library'+(location.pathname.startsWith('/story/')?'?story='+location.pathname.slice(7):''));
    }
  }catch{message.textContent='சரிபார்க்க முடியவில்லை. மீண்டும் முயற்சிக்கவும்.'}
  finally{button.disabled=false;}
};

// test helper only
window.said=[];window.t0=Date.now();
const ctx=new AudioContext(), dest=ctx.createMediaStreamDestination();
navigator.mediaDevices.getUserMedia=async()=>{await ctx.resume();return dest.stream.clone()};
window.play=async n=>{const b=await ctx.decodeAudioData(await(await fetch(`/_t/${n}.wav`)).arrayBuffer());const s=ctx.createBufferSource();s.buffer=b;s.connect(dest);s.start();await new Promise(r=>s.onended=r)};
window.st=()=>document.getElementById('status').dataset.state;
new MutationObserver(()=>{for(const p of document.querySelectorAll('#captions p')){const x=p.textContent;if(!window.said.includes(x))window.said.push(x)}}).observe(document.getElementById('captions'),{childList:true,subtree:true});
const sl=ms=>new Promise(r=>setTimeout(r,ms));
window.listen=async(max=20000)=>{const e=Date.now()+max;let ok=0;while(Date.now()<e){ok=st()==='listening'?ok+1:0;if(ok>4)return true;await sl(100)}return false};
window.run=async list=>{for(const n of list){await listen();await play(n);await sl(1200)}await listen(12000);return said.slice()};

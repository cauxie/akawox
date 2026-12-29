// Animated loading on every screen: splash, progress bar, button spinners, counters.
(function(){
  var splash=document.getElementById('splash'),bar=document.getElementById('progress');
  function done(){ if(splash) splash.classList.add('done'); if(bar){bar.style.width='100%'; setTimeout(function(){bar.style.opacity='0'},350);} }
  if(bar) bar.style.width='72%';
  window.addEventListener('load',function(){ setTimeout(done,420); });
  setTimeout(done,2400); // never trap the user
  document.addEventListener('click',function(e){
    var a=e.target.closest('a[href]'); if(!a) return;
    var href=a.getAttribute('href');
    if(href && href[0]!=='#' && !a.target && bar){ bar.style.opacity='1'; bar.style.width='82%'; if(splash) splash.classList.remove('done'); }
  });
  document.querySelectorAll('form').forEach(function(f){
    f.addEventListener('submit',function(){
      var b=f.querySelector('button[type=submit],button:not([type])');
      if(b){ b.classList.add('loading'); b.disabled=true; }
      if(bar){ bar.style.opacity='1'; bar.style.width='86%'; }
    });
  });
  // count-up stats
  document.querySelectorAll('[data-count]').forEach(function(el){
    var target=parseFloat(el.dataset.count||'0'),start=null;
    function step(ts){ if(!start)start=ts; var p=Math.min((ts-start)/1100,1);
      var v=target*(1-Math.pow(1-p,3));
      el.textContent='₦'+v.toLocaleString('en-NG',{maximumFractionDigits:0});
      if(p<1) requestAnimationFrame(step); }
    requestAnimationFrame(step);
  });
  // copy invite code
  document.querySelectorAll('[data-copy]').forEach(function(el){
    el.addEventListener('click',function(){
      if(navigator.clipboard) navigator.clipboard.writeText(el.dataset.copy);
      el.textContent='Copied ✓'; setTimeout(function(){el.textContent='Copy code';},1600);
    });
  });
  var burger=document.getElementById('burger'),drawer=document.getElementById('drawer'),scrim=document.getElementById('scrim');
  function toggle(o){ if(drawer)drawer.classList.toggle('open',o); if(scrim)scrim.classList.toggle('open',o); }
  if(burger)burger.addEventListener('click',function(){toggle(true)});
  if(scrim)scrim.addEventListener('click',function(){toggle(false)});
})();

/* BASEER (بصير) and BURHAN (برهان): the owner's robot characters, taken unchanged from raqeeb_audit_room_v0.7.html.
   robotSVG({role, mood, uid, pal}) returns an SVG string; ROBOT_CSS holds their mood animations. */
function robotSVG(o){
  var p=o.pal, id=o.uid||'r', av=o.variant==='avatar', isA=o.role==='auditor';
  var F=function(c,op){return 'fill:'+c+(op!=null?';fill-opacity:'+op:'');};
  var S=function(c,w,op){return 'fill:none;stroke:'+c+';stroke-width:'+w+';stroke-linecap:round;stroke-linejoin:round'+(op!=null?';stroke-opacity:'+op:'');};
  var OL='stroke:'+p.outline+';stroke-width:3';
  var shell='fill:url(#'+id+'-sh);'+OL;
  var glow=' filter="url(#'+id+'-gl)"';
  var g=[];
  var VX=av?84:0,VY=av?24:0,O=function(c,x,y){return '<g class="'+c+'" style="transform-origin:'+(x-VX)+'px '+(y-VY)+'px">';};
  g.push('<defs><linearGradient id="'+id+'-sh" x1="0" y1="0" x2="0.3" y2="1"><stop offset="0" style="stop-color:'+p.shell+'"/><stop offset="1" style="stop-color:'+p.shellShade+'"/></linearGradient>'+
    '<filter id="'+id+'-gl" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="3.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>');
  if(!av){
    g.push('<g class="ds-plat">');
    g.push('<ellipse cx="180" cy="424" rx="112" ry="18" style="'+F(p.accent,.12)+';stroke:'+p.accent+';stroke-width:3"'+glow+'/>');
    g.push('<ellipse cx="180" cy="424" rx="70" ry="9" style="'+S(p.accent,2,.55)+'"/>');
    g.push('</g>');
  }
  g.push(O('ds-body',180,300));
  g.push(O('ds-head',180,196));
  // antenna
  var ax=isA?228:132, bx=isA?214:146;
  g.push('<path d="M'+bx+' 78 L'+ax+' 38" style="'+S(p.joint,5)+'"/>');
  g.push('<circle class="ds-beacon" cx="'+ax+'" cy="34" r="9" style="'+F(p.accent)+'"'+glow+'/>');
  // headband
  g.push('<path d="M102 124 Q102 50 180 50 Q258 50 258 124" style="'+S(p.joint,12)+'"/>');
  g.push('</g>');
  // neck, legs, feet
  g.push('<rect x="166" y="186" width="28" height="24" rx="6" style="'+F(p.joint)+'"/>');
  if(!av){
    g.push('<rect x="146" y="306" width="28" height="88" rx="14" style="'+shell+'"/><rect x="186" y="306" width="28" height="88" rx="14" style="'+shell+'"/>');
    g.push('<circle cx="160" cy="352" r="8" style="'+F(p.joint)+';stroke:'+p.accent+';stroke-width:2"/><circle cx="200" cy="352" r="8" style="'+F(p.joint)+';stroke:'+p.accent+';stroke-width:2"/>');
    g.push('<rect x="132" y="388" width="50" height="24" rx="12" style="'+shell+'"/><rect x="178" y="388" width="50" height="24" rx="12" style="'+shell+'"/>');
    g.push('<rect x="132" y="294" width="96" height="22" rx="11" style="'+F(p.joint)+'"/>');
  }
  // torso + badge
  g.push('<rect x="122" y="202" width="116" height="104" rx="36" style="'+shell+'"/>');
  g.push('<path d="M136 228 Q128 256 140 282" style="'+S(p.accent,3,.8)+'"/><path d="M224 228 Q232 256 220 282" style="'+S(p.accent,3,.8)+'"/>');
  var hx=[],r=27;for(var i=0;i<6;i++){var a=Math.PI/180*(60*i-90);hx.push((180+r*Math.cos(a)).toFixed(1)+','+(252+r*Math.sin(a)).toFixed(1));}
  g.push('<polygon points="'+hx.join(' ')+'" style="'+F(p.joint)+';stroke:'+p.accent+';stroke-width:3"'+glow+'/>');
  g.push('<text x="180" y="260" text-anchor="middle" style="'+F(p.accent)+';font:700 22px \'JetBrains Mono\',ui-monospace,monospace">'+(isA?'02':'01')+'</text>');
  // arms
  function arm(d){return '<path d="'+d+'" style="'+S(p.outline,26)+'"/><path d="'+d+'" style="'+S(p.shell,20)+'"/>';}
  function hand(x,y){return '<circle cx="'+x+'" cy="'+y+'" r="13" style="'+shell+'"/>';}
  if(!isA){
    g.push(O('ds-armL',122,226)+arm('M122 226 L104 272 L146 284')+hand(150,284)+'</g>');
    g.push(O('ds-armR',238,226)+arm('M238 226 L262 268 L250 298'));
    g.push('<g transform="rotate(-12 268 260)"><rect x="232" y="212" width="72" height="96" rx="10" style="'+F(p.accentDeep,.92)+';stroke:'+p.accent+';stroke-width:2.5"'+glow+'/>'+
      '<circle cx="268" cy="240" r="14" style="'+S(p.accent,3)+'"/><path d="M261 240 l5 5 l9 -10" style="'+S(p.accent,3)+'"/>'+
      '<rect x="246" y="266" width="44" height="4" rx="2" style="'+F(p.accent,.7)+'"/><rect x="246" y="278" width="32" height="4" rx="2" style="'+F(p.accent,.5)+'"/><rect x="246" y="290" width="38" height="4" rx="2" style="'+F(p.accent,.35)+'"/></g>');
    g.push(hand(250,298)+'</g>');
  } else {
    g.push(O('ds-armR',238,226)+arm('M238 226 L276 262 L232 300')+hand(230,300)+'</g>');
    g.push(O('ds-armL',122,226)+arm('M122 226 L84 248 L74 184'));
    g.push('<path d="M72 176 L56 100" style="'+S(p.joint,11)+'"/>');
    g.push('<circle cx="40" cy="70" r="30" style="'+F(p.accent,.16)+';stroke:'+p.accent+';stroke-width:10"'+glow+'/>');
    g.push('<path d="M24 64 Q28 50 42 46" style="'+S('#ffffff',4,.55)+'"/>');
    g.push(hand(74,182)+'</g>');
  }
  g.push('<circle cx="122" cy="226" r="17" style="'+shell+'"/><circle cx="238" cy="226" r="17" style="'+shell+'"/>');
  // head
  g.push(O('ds-head',180,196));
  g.push('<rect x="100" y="64" width="160" height="130" rx="60" style="'+shell+'"/>');
  [100,260].forEach(function(x){g.push('<circle cx="'+x+'" cy="136" r="24" style="'+F(p.joint)+';'+OL+'"/><circle cx="'+x+'" cy="136" r="14" style="'+F(p.accentDeep)+';stroke:'+p.accent+';stroke-width:4"'+glow+'/>');});
  g.push('<rect x="118" y="90" width="124" height="88" rx="36" style="'+F(p.visor)+';stroke:'+p.accent+';stroke-width:1.5;stroke-opacity:.45"/>');
  var mood=o.mood||'idle';
  var A=function(x){return x.replace(/\$c/g,p.accent);};
  var EG=function(tf,inner){return '<g transform="'+tf+'"><g class="ds-eyes"'+glow+'>'+inner+'</g></g>';};
  var arcEye=function(cx,flat){return '<path d="M'+(cx-13)+' 137 Q'+cx+' '+(flat?129:122)+' '+(cx+13)+' 137" style="'+S(p.accent,5)+'"/>';};
  if(!isA){
    var e=function(rx,ry,hl){return '<ellipse cx="154" cy="132" rx="'+rx+'" ry="'+ry+'" style="'+F(p.accent)+'"/><ellipse cx="206" cy="132" rx="'+rx+'" ry="'+ry+'" style="'+F(p.accent)+'"/>'+
      (hl?'<circle cx="'+(154-rx*.3)+'" cy="'+(132-ry*.38)+'" r="'+hl+'" style="'+F('#ffffff',.85)+'"/><circle cx="'+(206-rx*.3)+'" cy="'+(132-ry*.38)+'" r="'+hl+'" style="'+F('#ffffff',.85)+'"/>':'');};
    var eyes={idle:EG('',e(13,16,3.5)),thinking:EG('translate(-5 -7)',e(12,13,3)),browsing:EG('translate(8 0)',e(13,16,3.5)),typing:EG('translate(0 7)',e(13,9,0)),
      testing:EG('',e(13,16,3.5)),alert:EG('',e(16,20,4.5)),evidence:EG('',arcEye(154)+'<ellipse cx="206" cy="132" rx="13" ry="16" style="'+F(p.accent)+'"/>'),
      talking:EG('',e(13,16,3.5)),success:EG('',arcEye(154)+arcEye(206))};
    var mouths={idle:'M166 157 Q180 167 194 157',thinking:'M172 161 L188 158',browsing:'M166 157 Q180 167 194 157',typing:'M170 161 L190 161',testing:'M170 160 L190 160',
      evidence:'M166 157 Q180 167 194 157',success:'M162 154 Q180 172 198 154'};
    g.push(eyes[mood]||eyes.idle);
    if(mood==='alert')g.push('<circle cx="180" cy="161" r="5" style="'+S(p.accent,3)+'"'+glow+'/>');
    else if(mood==='talking')g.push('<ellipse cx="180" cy="160" rx="9" ry="6" style="'+F(p.accent)+'"'+glow+'/>');
    else g.push('<path d="'+(mouths[mood]||mouths.idle)+'" style="'+S(p.accent,3.5)+'"'+glow+'/>');
  } else {
    var L='<path d="M134 122 L170 135 Q168 152 153 152 Q137 150 134 122 Z" style="'+F(p.accent)+'"/>',R='<path d="M226 122 L190 135 Q192 152 207 152 Q223 150 226 122 Z" style="'+F(p.accent)+'"/>';
    var sq=function(k){return 'translate(180 138) scale(1 '+k+') translate(-180 -138)';};
    var beyes={idle:EG('',L+R),thinking:EG('translate(-4 -6)',L+R),browsing:EG('translate(8 0)',L+R),typing:EG('translate(0 6) '+sq(.6),L+R),testing:EG('',L+R),
      alert:EG('translate(180 138) scale(1.14) translate(-180 -138)',L+R),evidence:EG('',('<g transform="translate(153 138) scale(1 .4) translate(-153 -138)">'+L+'</g>')+R),
      talking:EG('',L+R),success:EG('',arcEye(153,1)+arcEye(207,1))};
    var bm={idle:'M170 163 L190 163',thinking:'M173 163 L187 163',browsing:'M170 163 L190 163',typing:'M170 163 L190 163',testing:'M170 163 L190 163',
      alert:'M166 164 l4 -3 l4 3 l4 -3 l4 3 l4 -3 l4 3',evidence:'M170 163 L190 163',success:'M168 160 Q180 167 192 160'};
    g.push(beyes[mood]||beyes.idle);
    if(mood==='talking')g.push('<ellipse cx="180" cy="162" rx="8" ry="5" style="'+F(p.accent)+'"'+glow+'/>');
    else g.push('<path d="'+(bm[mood]||bm.idle)+'" style="'+S(p.accent,3,.85)+'"/>');
  }
  g.push('</g>');
  if(!isA && !av && mood==='idle'){
    g.push('<g transform="rotate(8 284 82)"><rect x="262" y="58" width="46" height="46" rx="8" style="'+F(p.accentDeep,.6)+';stroke:'+p.accent+';stroke-width:2"'+glow+'/><circle cx="281" cy="77" r="9" style="'+S(p.accent,3)+'"/><path d="M288 84 L297 93" style="'+S(p.accent,3.5)+'"/></g>');
  }
  if(mood!=='idle'){
    var cx=isA?108:252,cy=54,c=mood==='alert'?(p.alert||p.accent):mood==='success'?(p.pass||p.accent):p.accent,ic='';
    var t=function(dx,dy){return (cx+dx)+' '+(cy+dy);};
    if(mood==='thinking')ic=[-7,0,7].map(function(d){return '<circle cx="'+(cx+d)+'" cy="'+cy+'" r="2.6" style="'+F(c)+'"/>';}).join('');
    if(mood==='browsing')ic='<path d="M'+t(-5,-9)+' L'+t(7,2)+' L'+t(1,3)+' L'+t(4,9)+' L'+t(1,10)+' L'+t(-2,4)+' L'+t(-5,7)+' Z" style="'+F(c)+'"/>';
    if(mood==='typing')ic='<rect x="'+(cx-10)+'" y="'+(cy-6)+'" width="20" height="12" rx="2.5" style="'+S(c,2.2)+'"/><path d="M'+t(-5,-1)+' h2 M'+t(-1,-1)+' h2 M'+t(3,-1)+' h2 M'+t(-5,3)+' h10" style="'+S(c,2)+'"/>';
    if(mood==='testing')ic='<circle cx="'+cx+'" cy="'+cy+'" r="8" style="'+S(c,3)+';stroke-dasharray:34 16"/>';
    if(mood==='alert')ic='<path d="M'+t(0,-10)+' L'+t(10,8)+' L'+t(-10,8)+' Z" style="'+S(c,2.5)+'"/><path d="M'+t(0,-3)+' L'+t(0,2)+'" style="'+S(c,2.6)+'"/><circle cx="'+cx+'" cy="'+(cy+5)+'" r="1.5" style="'+F(c)+'"/>';
    if(mood==='evidence')ic='<path d="M'+t(-6,-9)+' h8 l4 4 v14 h-12 Z" style="'+S(c,2.2)+'"/><path d="M'+t(-3,-1)+' h6 M'+t(-3,3)+' h6" style="'+S(c,1.8)+'"/>';
    if(mood==='talking')ic='<path d="M'+t(-10,-7)+' h20 v12 h-12 l-5 5 v-5 h-3 Z" style="'+S(c,2.2)+'"/><circle cx="'+(cx-4)+'" cy="'+(cy-1)+'" r="1.6" style="'+F(c)+'"/><circle cx="'+(cx+1)+'" cy="'+(cy-1)+'" r="1.6" style="'+F(c)+'"/><circle cx="'+(cx+6)+'" cy="'+(cy-1)+'" r="1.6" style="'+F(c)+'"/>';
    if(mood==='success')ic='<path d="M'+t(-7,0)+' l5 5 l9 -10" style="'+S(c,3)+'"/>';
    g.push('<g class="ds-mood"><circle cx="'+cx+'" cy="'+cy+'" r="18" style="'+F(p.accentDeep)+';stroke:'+c+';stroke-width:2.5"'+glow+'/>'+ic+'</g>');
  }
  g.push('</g>');
  if(o.animate)g.push('<style>'+ROBOT_CSS+'</style>');
  var vb=av?'84 24 192 192':'0 0 360 460';
  return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="'+vb+'" class="ds-robot" data-role="'+(isA?'auditor':'inspector')+'" data-mood="'+mood+'" role="img" aria-label="'+(isA?'BURHAN · برهان — Quality Auditor':'BASEER · بصير — Platform Inspector')+'">'+g.join('')+'</svg>';
}

var ROBOT_CSS='.ds-robot [class^=ds-]{transform-box:view-box}'+
'.ds-body{animation:ds-float 3.4s ease-in-out infinite}@keyframes ds-float{50%{transform:translateY(-5px)}}'+
'.ds-plat{animation:ds-plat 3.4s ease-in-out infinite}@keyframes ds-plat{50%{opacity:.55}}'+
'.ds-eyes{transform-box:fill-box!important;transform-origin:center;animation:ds-blink 5.2s infinite}[data-role=auditor] .ds-eyes{animation-delay:1.7s}@keyframes ds-blink{0%,91%,100%{transform:scaleY(1)}94%{transform:scaleY(.08)}}'+
'.ds-beacon{animation:ds-beacon 2.4s ease-in-out infinite}@keyframes ds-beacon{50%{opacity:.4}}'+
'.ds-mood{transform-box:fill-box!important;transform-origin:center;animation:ds-bob 1.8s ease-in-out infinite}@keyframes ds-bob{50%{transform:translateY(-4px) scale(1.06)}}'+
'.ds-head{animation:ds-hidle 6s ease-in-out infinite}@keyframes ds-hidle{30%{transform:rotate(-3deg)}70%{transform:rotate(3deg)}}'+
'.ds-armL{animation:ds-swayL 4s ease-in-out infinite}@keyframes ds-swayL{50%{transform:rotate(4deg)}}'+
'.ds-armR{animation:ds-swayR 4.6s ease-in-out infinite}@keyframes ds-swayR{50%{transform:rotate(-4deg)}}'+
'[data-mood=thinking] .ds-head{animation:ds-think 4s ease-in-out infinite}@keyframes ds-think{0%,100%{transform:rotate(-5deg)}50%{transform:rotate(-10deg) translateY(-2px)}}'+
'[data-role=inspector][data-mood=thinking] .ds-armL{animation:ds-chin 4s ease-in-out infinite}@keyframes ds-chin{50%{transform:rotate(-14deg)}}'+
'[data-mood=browsing] .ds-head{animation:ds-look 2.6s ease-in-out infinite}@keyframes ds-look{0%,100%{transform:rotate(-8deg)}50%{transform:rotate(8deg)}}'+
'[data-mood=typing] .ds-armL{animation:ds-tapL .32s ease-in-out infinite alternate}[data-mood=typing] .ds-armR{animation:ds-tapR .32s ease-in-out .16s infinite alternate}'+
'@keyframes ds-tapL{to{transform:rotate(-7deg)}}@keyframes ds-tapR{to{transform:rotate(7deg)}}[data-mood=typing] .ds-head{animation:ds-down 1.2s ease-in-out infinite}@keyframes ds-down{50%{transform:rotate(2deg) translateY(2px)}}'+
'[data-role=inspector][data-mood=testing] .ds-armR{animation:ds-raise 1.6s ease-in-out infinite}@keyframes ds-raise{50%{transform:rotate(-16deg)}}'+
'[data-role=auditor][data-mood=testing] .ds-armL,[data-role=auditor][data-mood=browsing] .ds-armL,[data-role=auditor][data-mood=evidence] .ds-armL{animation:ds-scan 2.2s ease-in-out infinite}@keyframes ds-scan{0%,100%{transform:rotate(-14deg)}50%{transform:rotate(12deg)}}'+
'[data-mood=alert] .ds-body{animation:ds-jump .9s ease-out infinite}@keyframes ds-jump{15%{transform:translateY(-14px)}32%,100%{transform:translateY(0)}}'+
'[data-mood=alert] .ds-head{animation:ds-shake .45s ease-in-out infinite}@keyframes ds-shake{25%{transform:rotate(-5deg)}75%{transform:rotate(5deg)}}'+
'[data-role=inspector][data-mood=alert] .ds-armL{animation:ds-up 0.9s ease-out infinite}@keyframes ds-up{15%{transform:rotate(38deg)}40%,100%{transform:rotate(0)}}'+
'[data-role=auditor][data-mood=alert] .ds-armL{animation:ds-thrust .9s ease-out infinite}@keyframes ds-thrust{15%{transform:rotate(16deg)}40%,100%{transform:rotate(0)}}'+
'[data-role=inspector][data-mood=evidence] .ds-armR{animation:ds-show 2s ease-in-out infinite}@keyframes ds-show{50%{transform:rotate(-22deg)}}'+
'[data-mood=talking] .ds-head{animation:ds-nod .8s ease-in-out infinite}@keyframes ds-nod{50%{transform:rotate(3deg) translateY(2px)}}'+
'[data-role=inspector][data-mood=talking] .ds-armL{animation:ds-gest 1.6s ease-in-out infinite}@keyframes ds-gest{50%{transform:rotate(22deg)}}'+
'[data-mood=success] .ds-body{animation:ds-hop 1.4s ease-in-out infinite}@keyframes ds-hop{20%{transform:translateY(-12px)}40%,100%{transform:translateY(0)}}'+
'[data-role=inspector][data-mood=success] .ds-armL{animation:ds-wave .5s ease-in-out infinite alternate}@keyframes ds-wave{from{transform:rotate(30deg)}to{transform:rotate(62deg)}}'+
'[data-role=auditor][data-mood=success] .ds-armL{animation:ds-cheer 1.4s ease-in-out infinite}@keyframes ds-cheer{20%{transform:rotate(10deg)}}'+
'@media (prefers-reduced-motion:reduce){.ds-robot *{animation:none!important}}';

/* Raqeeb serves style-src 'self' (no inline styles), so style="…" becomes SVG presentation attributes and the mood
   animations (ROBOT_CSS) live in style.css. Colours must therefore be literal values, not var(). */
function robotMarkup(o){
  return robotSVG(o).replace(/ style="([^"]*)"/g,function(m,css){
    return css.split(';').filter(Boolean).map(function(d){var i=d.indexOf(':'),k=d.slice(0,i).trim(),v=d.slice(i+1).trim();
      if(k==='font'){var p=v.match(/^(\d+)\s+([\d.]+)px\s+(.*)$/);return ' font-weight="'+p[1]+'" font-size="'+p[2]+'" font-family="'+p[3].replace(/"/g,"'")+'"';}
      return ' '+k+'="'+v+'"';}).join('');});
}

(() => {
  'use strict';

  const line = d => `<path d="${d}"/>`;
  const ring = (x, y, r) => `<circle cx="${x}" cy="${y}" r="${r}"/>`;
  const dot = (x, y, r) => `<circle cx="${x}" cy="${y}" r="${r}" stroke="none" fill="currentColor"/>`;
  const marks = Object.freeze({
    moon: line('M10 2.5A9.65 9.65 0 1 0 21.5 16 9 9 0 0 1 10 2.5Z') + dot(16.3, 7.3, 1.85),
    sun: dot(12, 10.8, 3.8) + line('M12 1.6v2.2M3.9 4.1l1.8 1.7M20.1 4.1l-1.8 1.7M1.8 11h2.3M22.2 11h-2.3M2 17.4h20M8 21h8'),
    check: ring(12, 12, 9.35) + line('m7.5 12 3.1 3.2 6.3-6.6'),
    stack: line('M7.5 4.5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-10a2 2 0 0 1-2-2Z M2.5 7.5v12a2 2 0 0 0 2 2h12 M11 9.5l2.4 2.4 4.6-5'),
    edit: line('M3.2 20.8l1.2-5.2L16.7 3.3a2 2 0 0 1 2.8 0l1.2 1.2a2 2 0 0 1 0 2.8L8.4 19.6Z M14.4 5.6l4 4M4.4 15.6l4 4'),
    search: ring(10.3, 10.3, 7.3) + line('m15.5 15.5 5.7 5.7'),
    filter: line('M3 7h9m5 0h4M3 17h4m5 0h9') + ring(14.5, 7, 2.5) + ring(9.5, 17, 2.5),
    team: ring(9, 8, 3.65) + line('M2 20c.2-4 3-6.1 7-6.1s6.8 2.1 7 6.1M15.5 4.8a3.5 3.5 0 0 1 0 6.7M17.2 14.1c3 .8 4.6 2.7 4.8 5.9'),
    archive: line('M3.5 3.5h17a1 1 0 0 1 1 1V8h-19V4.5a1 1 0 0 1 1-1ZM4 8v10.5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8M9 12h6'),
    folder: line('M2.5 17.8V6a2 2 0 0 1 2-2h4.6l2.8 2.8h7.6a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2ZM3 10h18'),
    right: line('m9 5.5 6.5 6.5L9 18.5'),
    close: line('m5.5 5.5 13 13M18.5 5.5l-13 13'),
    back: line('M21 12H3.5m7.2-7.2L3.5 12l7.2 7.2'),
    send: line('M2.5 10.5 21 3l-7.5 18-3.2-7.7ZM10.3 13.3 21 3'),
    pause: line('M7.5 4.5v15m9-15v15'),
    play: line('M6.5 4.7a1 1 0 0 1 1.5-.86L20 11.14a1 1 0 0 1 0 1.72L8 20.16a1 1 0 0 1-1.5-.86Z'),
    idea: line('M9 17.5C9 14 5.5 14 5.5 9a6.5 6.5 0 0 1 13 0c0 5-3.5 5-3.5 8.5ZM10 21h4M12 17.5V12l-2-2m2 2 2-2'),
    clock: ring(12, 12, 9.35) + line('M12 6.5V12l4 2.5'),
    refresh: line('M20.5 4v5h-5M3.5 20v-5h5M20.3 9A8.8 8.8 0 0 0 3.7 9m0 6a8.8 8.8 0 0 0 16.6 0'),
    plus: line('M4 12h16M12 4v16'),
    more: [4.8, 12, 19.2].map(x => dot(x, 12, 1.65)).join(''),
    down: line('m5.5 9 6.5 6.5L18.5 9'),
    note: line('M14.5 21H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v10.5ZM20 15.5h-4a1.5 1.5 0 0 0-1.5 1.5v4M8 8h8M8 12h5'),
    settings: ring(12, 12, 3.2) + line('M10 2.4h4l.7 2.5 2.2 1.3 2.5-.7 2 3.5-1.9 1.8v2.4l1.9 1.8-2 3.5-2.5-.7-2.2 1.3-.7 2.5h-4l-.7-2.5-2.2-1.3-2.5.7-2-3.5 1.9-1.8v-2.4L2.6 9l2-3.5 2.5.7 2.2-1.3Z'),
    alert: line('M10.45 4.35a1.8 1.8 0 0 1 3.1 0l8.1 13.45a1.8 1.8 0 0 1-1.55 2.7H3.9a1.8 1.8 0 0 1-1.55-2.7ZM12 9v4.5') + dot(12, 17, 1),
    copy: line('M9 7h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2ZM3 16V5a2 2 0 0 1 2-2h11'),
    layers: line('M12 3 2.5 8 12 13 21.5 8ZM2.5 12.5 12 17.5 21.5 12.5M2.5 17 12 22 21.5 17'),
    shield: line('M12 2.8 4.2 6v5.6c0 5 3.3 8.3 7.8 9.6 4.5-1.3 7.8-4.6 7.8-9.6V6ZM9 12l2.1 2.1 4.1-4.3'),
    undo: line('M9 7H4v5M4.5 11.5A7.8 7.8 0 1 1 6.8 18'),
    stop: '<rect x="5" y="5" width="14" height="14" rx="2.2"/>'
  });

  globalThis.icon = function icon(name, size = 20) {
    if (typeof name !== 'string' || !Object.prototype.hasOwnProperty.call(marks, name)) return '';
    const side = Number.isFinite(size) && size > 0 ? size : 20;
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${side}" height="${side}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${marks[name]}</svg>`;
  };
})();

// Small enamel portraits, drawn in a common 48-unit frame.
function portrait(n){
 const circle=(x,y,r,color)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${color}" stroke="none"/>`;
 const face=(fur,ear,nose)=>`<path fill="${fur}" d="M7 28Q7 10 24 10T41 28Q41 42 24 42T7 28Z"/>
 ${circle(16.5,26,1.9,'#412921')}${circle(31.5,26,1.9,'#412921')}${circle(12,31,2.3,ear)}${circle(36,31,2.3,ear)}
 <ellipse cx="24" cy="32" rx="7.8" ry="5.8" fill="${nose}" stroke="none"/><path fill="#522f21" d="M21.6 29Q24 28 26.4 29L24 31Z"/><path d="M24 31v1q-2 3-4 1m4-1q2 3 4 1" fill="none"/>`;
 const glyph={
 'Dots':`<path fill="#ea8c2c" d="M17 5Q24-2 31 5Q42 3 42 15Q51 21 45 29Q48 39 37 41Q32 49 24 45Q16 49 11 41Q1 40 3 29Q-3 23 6 15Q5 4 17 5Z"/>
 <g transform="translate(3.8 4.2) scale(.84)"><circle cx="9" cy="15" r="6" fill="#ffcc59"/><circle cx="39" cy="15" r="6" fill="#ffcc59"/>${face('#ffda77','#ef8961','#fff4c5')}</g><path d="M20 9l2 4 3-4 2 3 2-4" fill="#cf6c28"/>`,
 'Codex':`<g fill="#b97b56"><circle cx="10" cy="12" r="7.1"/><circle cx="38" cy="12" r="7.1"/></g>${circle(10,12,4,'#623621')}${circle(38,12,4,'#623621')}${face('#bb7c51','#f2a476','#ffe1b5')}<path d="M15 19l3-1m12 0 3 1" fill="none"/>`,
 'Gemini':`<path d="M32 31l11-9-2 8 5 4-11 2" fill="#41818b"/><path fill="#6cb4c1" d="M6 25Q6 8 21 9L26 5L25 10Q33 9 36 24L40 35Q31 44 19 42Q4 40 6 25Z"/><path d="M6 26Q12 18 22 26T36 38Q9 50 6 26" fill="#fff7e7" stroke="none"/><path d="M25 27Q33 23 39 34Q29 40 25 27Z" fill="#438593"/><path d="M9 24L1 27 10 29Z" fill="#ffbb43"/>${circle(15,21,2.3,'#302821')}${circle(14.5,20.4,.7,'white')}${circle(20,26,2.4,'#ec9875')}`,
 'Antigravity':`<g transform="translate(1 6) scale(.96 .9)">${face('#fff7f5','#f8abba','#ffe6ef')}</g><path d="M12 20C-3-1 14-8 20 16M28 16C28-7 48-1 36 20" fill="#fff7f5"/><path d="M14 15Q6 1 13 8L17 15M31 15Q34 2 37 7L34 16" fill="#efafbd" stroke="none"/>`
 };
 const host=(typeof db==='object'&&db?.host_members)?(Object.entries(db.host_members).find(([,v])=>v===n)?.[0]||n):n;
 const g=glyph[host];
 return g?`<svg viewBox="0 0 48 48" aria-hidden="true" fill="none" stroke="${host==='Gemini'?'#294752':host==='Antigravity'?'#72536c':'#623716'}" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.65">${g}</svg>`:icon('team',18);
}

// The amber strokes encode the exact fraction with a partial final ray.
function sunrise(done,total){
 const fraction=total>0?Math.max(0,Math.min(1,done/total)):0;
 let seed=1368;
 const random=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296);
 let rays='',trees='',hatches='',glints='';
 // Keep clear visual separation between lit amber rays and soft unlit outlines, even at phone scale.
 const count=15, lit=count*fraction, split=lit-Math.floor(lit);
 for(let i=0;i<count;i++){
  const theta=14+152*i/(count-1), part=lit-i;
  if(part>=1){
   rays+=`<path transform="rotate(${theta})" d="M73-3.1L115-5.2a5.2 5.2 0 0 1 0 10.4L73 3.1a3.1 3.1 0 0 1 0-6.2Z" fill="url(#ray-lit)" stroke="#b65b06" stroke-width="1.35"/>`;
  }else if(part>0){
   rays+=`<path transform="rotate(${theta})" d="M73.5-2.8L113-4.6a4.6 4.6 0 0 1 0 9.2L73.5 2.8a2.8 2.8 0 0 1 0-5.6Z" fill="url(#ray-part)" stroke="#c37b24" stroke-width="1.3"/>`;
  }else{
   rays+=`<path transform="rotate(${theta})" d="M75-2.1L109-3.4a3.4 3.4 0 0 1 0 6.8L75 2.1a2.1 2.1 0 0 1 0-4.2Z" fill="#fffaf0" fill-opacity=".36" stroke="#c8a06d" stroke-opacity=".62" stroke-width="1.2"/>`;
  }
 }
 const pine=(x,y,h,ink)=>`<use href="#fir" transform="translate(${x} ${y}) scale(${h/50})" fill="${ink}"/>`;
 for(let i=0;i<108;i++){
  let x=510+random()*355,y=177-(x-510)*.18+9*Math.sin(x/36);
  trees+=pine(x,y,5+random()*17,'#d29955');
 }
 for(let i=0;i<55;i++){
  let x=120+random()*245; trees+=pine(x,179+Math.cos(x/60)*8,4+random()*17,'#e4ac53')
 }
 for(let i=0;i<21;i++){
  hatches+=`<path d="M${i*11-62} 219 Q${260+i*7} ${116+i*4} ${472+i*9} 226M${485+i*10} 219 Q${690+i*6} ${128+i*4} 860 ${149+i*4}"/>`;
  glints+=`<path d="M${392+random()*100} ${136+random()*40}h${random()*35+7}"/>`;
 }
 return `<svg class="land" viewBox="0 0 840 210" preserveAspectRatio="xMaxYMax meet" role="img" aria-label="${total?'已完成 '+done+' / '+total+' 项正式任务，金色光芒表示完成占比':'暂无正式任务'}">
 <defs>
 <linearGradient id="ray-lit" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#e57d08"/><stop offset="1" stop-color="#f6a614"/></linearGradient>
 <linearGradient id="ray-part" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#e6820a"/><stop offset="${split}" stop-color="#f29f12"/><stop offset="${split}" stop-color="#fffaf0" stop-opacity=".42"/><stop offset="1" stop-color="#fffaf0" stop-opacity=".34"/></linearGradient>
 <linearGradient id="sky" x2="0" y2="1"><stop stop-color="#fff6de"/><stop offset=".67" stop-color="#ffe5a6"/><stop offset="1" stop-color="#fff1cc"/></linearGradient>
 <linearGradient id="sun" x2="0" y2="1"><stop stop-color="#ffb925"/><stop offset=".55" stop-color="#f68215"/><stop offset="1" stop-color="#f26e1b"/></linearGradient>
 <linearGradient id="meadow"><stop stop-color="#ffe18b"/><stop offset=".72" stop-color="#ffc555"/><stop offset="1" stop-color="#efa13e"/></linearGradient>
 <path id="fir" d="M0-50L-6-30-3-32-10-19-5-21-13-6-2-8-1 1H1L2-8 13-6 5-21 10-19 3-32 6-30Z"/>
 <clipPath id="fields"><path d="M0 155Q110 134 242 170T469 210H0ZM420 212Q521 181 633 168T840 136V215Z"/></clipPath>
 <filter id="grit"><feTurbulence type="fractalNoise" baseFrequency=".14 .68" numOctaves="3" stitchTiles="stitch"/></filter>
 </defs>
 <path fill="url(#sky)" d="M0 0H840V210H0Z"/>
 <g fill="#fffbed" opacity=".95"><path d="M102 83Q130 80 152 75Q170 53 197 62Q227 19 266 56Q280 49 296 66L349 73Q209 75 102 83M560 54Q590 51 616 46Q627 29 646 36Q673 2 705 35Q718 31 730 43L797 52Z"/><path d="M280 95h84l-33 3h-65M501 78h93l-44 4h-70M724 70h79l-14 3Z"/></g>
 <g transform="translate(432 ${143-11*fraction})"><g transform="scale(-1 -1)">${rays}</g><circle r="62" fill="url(#sun)"/></g>
 <g fill="none" stroke="#9d5f30" stroke-linecap="round" stroke-width="2.1"><path d="M258 49q7-2 12 4 1-7 10-8M299 35q4 0 7 4 2-6 8-6M291 66q6-1 10 3 2-6 9-7"/></g>
 <path d="M0 122L113 72 205 111 245 98 332 133 385 141H483L537 132 600 92 656 105 741 71 840 93V159H0Z" fill="#f7ce88"/>
 <path d="M0 146L135 110 217 133 270 118 369 145 510 147 559 129 602 121 647 108 693 126 800 90 840 82V170H0Z" fill="#e9b065"/>
 <path d="M339 141H528" stroke="#ba7e38" stroke-width="1.8"/>
 <path fill="#ffe7a0" d="M0 141H840V210H0Z"/><g stroke="#fffbe2" stroke-width="2">${glints}</g>
 <path d="M0 110Q113 85 226 135T427 164Q399 175 365 176Q461 179 512 201L438 215H0Z" fill="#f0b24d"/>
 <path d="M460 185Q555 156 611 138T840 94V210H479L552 187Z" fill="#da984d"/>
 ${trees}
 <path d="M0 155Q110 134 242 170T469 210H0ZM420 212Q521 181 633 168T840 136V215Z" fill="url(#meadow)"/>
 <g clip-path="url(#fields)" stroke="#b66b32" stroke-width="1.25" opacity=".42" fill="none">${hatches}</g>
 <g transform="translate(626 123)">
 <path d="M25-17V-30H32V-14" fill="#a84e2a"/><path d="M29-35q-18-10 1-13t-3-12" fill="none" stroke="#fff9df" stroke-width="5" stroke-linecap="round"/>
 <path fill="#fffae5" d="M-9 4L9-15 29 3V29H-9Z"/><path fill="#ffd977" d="M29 3H67V29H29Z"/><path fill="#ad4a1f" d="M-15 5L8-20H49L73 5H27L8-14-10 5Z"/>
 <path d="M5 30V13H15V30M36 13h7v9h-7zM52 13h7v9h-7z" fill="#894c29"/><circle cx="9" cy="3" r="3" fill="#9c5529"/></g>
 <g opacity=".82">${[[566,166,42],[591,161,66],[608,160,34],[711,156,52],[740,158,82],[765,158,64],[801,166,94],[834,150,70],[177,190,56],[264,198,44],[283,197,62],[304,200,32]].map(([x,y,h],i)=>pine(x,y,h,['#b98348','#ad753d','#c38e52'][i%3])).join('')}</g>
 <path d="M521 212Q600 145 711 154T840 120V213Z" fill="#c58446"/><path d="M628 212Q766 158 840 148V210H0V171Q159 144 365 210Z" fill="#a46939"/>
 <g stroke="#ffd88b" fill="none" opacity=".62">${Array.from({length:14},(_,i)=>`<path d="M${650+14*i} 222Q${700+15*i} 180 858 ${146+i*6}"/>`).join('')}</g>
 <path filter="url(#grit)" opacity=".16" style="mix-blend-mode:multiply" d="M0 0H840V210H0Z"/>
 </svg>`;
}


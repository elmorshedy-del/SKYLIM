'use strict';
const configs = [
 {guests:6, checked:2, carry:3, setup:'All three rows in use', title:'Up to 6 guests'},
 {guests:4, checked:4, carry:4, setup:'Part of the third row folded', title:'4 guests'},
 {guests:3, checked:6, carry:4, setup:'Third row folded', title:'Up to 3 guests'}
];
const amenities = [
 ['Work','Onboard Wi-Fi; network details beside your seat','Fast charging: USB-C and Lightning','Quiet for calls on request','Today’s newspapers'],
 ['Comfort','Individual second-row captain’s chairs','Panoramic sunroof with a shade','Cabin temperature set before pickup'],
 ['Refreshment','Chilled still water','Complimentary snacks','Unscented refresh towels'],
 ['Care','Umbrella at the door','Help with every bag','Child seat on request']
];
const slides = [
 {file:'cabin-editorial-sun.webp', label:'The cabin', title:'Settle in.', alt:'Sunlight through the Escalade’s panoramic roof falling on two black leather captain’s chairs'},
 {file:'cabin-work-curbside.webp', label:'Work', title:'Use the time between meetings.', alt:'A traveler using a laptop on their lap in an Escalade captain’s chair, viewed through the open rear door'},
 {file:'cabin-unwind-mood.webp', label:'Unwind', title:'Take a moment for yourself.', alt:'A passenger watching the waterfront at sunset from a rear captain’s chair'},
 {file:'cabin-refresh-mood.webp', label:'Refresh', title:'Something chilled after the flight.', alt:'A chilled bottle of still water, a folded towel, and a wrapped snack with an airport softly out of focus'},
 {file:'cabin-bags-mood.webp', label:'Arrival', title:'Leave the bags to your chauffeur.', alt:'A chauffeur guiding a suitcase toward the open Escalade hatch under a hotel canopy on a rainy night'}
];
let selectedSlide = 0;
const art = '<figure class="gallery" role="region" aria-roledescription="carousel" aria-label="The Escalade experience" tabindex="0"><div class="gallery-image"><img class="cabin-img" src="'+slides[0].file+'" width="1536" height="1024" alt="'+slides[0].alt+'" draggable="false"></div><figcaption class="gallery-caption"><div><p class="gallery-label">The cabin <span>· Concept imagery</span></p><p class="gallery-title" aria-live="polite">Settle in.</p></div><div class="gallery-controls"><button type="button" data-step="-1" aria-label="Previous cabin photo"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10.5 3 5.5 8l5 5"/></svg></button><button type="button" data-step="1" aria-label="Next cabin photo"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="m5.5 3 5 5-5 5"/></svg></button></div></figcaption><div class="gallery-thumbs" aria-label="Choose a cabin photo">'+slides.map((s,i)=>'<button type="button" data-slide="'+i+'" aria-label="Show '+s.label+' photo" aria-pressed="'+(i===0)+'"><img src="'+s.file.replace('.webp','-thumb.webp')+'" alt="" width="90" height="52"><span>'+s.label+'</span></button>').join('')+'</div></figure>';
function showSlide(next){
  const gallery=root.querySelector('.gallery');
  if(!gallery)return;
  selectedSlide=(next+slides.length)%slides.length;
  const slide=slides[selectedSlide];
  const img=gallery.querySelector('.cabin-img');
  img.src=slide.file;
  img.alt=slide.alt;
  gallery.querySelector('.gallery-label').firstChild.nodeValue=slide.label+' ';
  gallery.querySelector('.gallery-title').textContent=slide.title;
  gallery.querySelectorAll('[data-slide]').forEach((b,i)=>b.setAttribute('aria-pressed',String(i===selectedSlide)));
}
const label = '<p class="caps">The Cadillac Escalade</p>';
const action = '<button class="action" type="button" data-reserve>Reserve your Escalade</button>';
const fitLink = '<a class="underlink" href="#capacity">See what fits</a>';
const fitNote = '<p class="fine">Checked cases up to about 28 in. Carry-ons are cabin-size roll-aboards or holdalls. Bringing golf clubs, skis or a stroller? Add them in your reservation notes so we can confirm the fit.</p>';
const comfortLine = '<div class="signatures"><div><strong>Captain’s chairs</strong><span>Two individual leather seats in the second row.</span></div><div><strong>Panoramic roof</strong><span>Open the shade for the view, or close it for privacy.</span></div><div><strong>Onboard Wi-Fi</strong><span>Network details are on the card beside your seat.</span></div></div>';
function showAmenities(){
 return '<details class="amenities"><summary>See every onboard amenity</summary><div class="amenity-grid">'+amenities.map(([title,...items])=>'<div><h3>'+title+'</h3><ul>'+items.map(i=>'<li>'+i+'</li>').join('')+'</ul></div>').join('')+'</div></details>';
}
function fitCards(){
 return '<section class="capacity" id="capacity" aria-labelledby="cap-title"><div class="section-title"><div><p class="caps">Seating &amp; luggage</p><h2 id="cap-title">What fits.</h2></div><p>The more seats you need, the less room there is for luggage.</p></div><div class="config-list">'+configs.map(c=>'<article><h3>'+c.title+'</h3><p><strong>'+c.checked+'</strong> checked <b>+</b> <strong>'+c.carry+'</strong> carry-ons</p><span>'+c.setup+'</span></article>').join('')+'</div>'+fitNote+'</section>';
}
function sceneA(){
 return '<section class="split"><div class="story">'+label+'<h1>A private lounge<br>that happens<br>to move.</h1><p>Take a call before your next meeting, catch up on work with onboard Wi-Fi and fast charging, or settle in with chilled water after a long flight. Your chauffeur handles the luggage and sets the cabin to your preferred temperature, with your choice of music or quiet.</p><div class="actions">'+action+fitLink+'</div></div>'+art+'</section>'+comfortLine+fitCards()+showAmenities();
}
const root = document.querySelector('#concept');
const dialog = document.querySelector('dialog');
root.addEventListener('click',e=>{
 const btn=e.target.closest('button');if(!btn)return;
 if(btn.hasAttribute('data-slide')){
  showSlide(Number(btn.dataset.slide));
 }else if(btn.hasAttribute('data-step')){
  showSlide(selectedSlide+Number(btn.dataset.step));
 }else if(btn.matches('[data-reserve]')){
  dialog.showModal();
 }
});
root.addEventListener('keydown',e=>{
 if(!e.target.closest('.gallery')||!['ArrowLeft','ArrowRight'].includes(e.key))return;
 e.preventDefault();
 showSlide(selectedSlide+(e.key==='ArrowRight'?1:-1));
});
let swipe=null;
root.addEventListener('pointerdown',e=>{
 swipe=e.pointerType==='touch'&&e.target.closest('.gallery-image') ? [e.clientX,e.clientY] : null;
});
root.addEventListener('pointercancel',()=>{swipe=null;});
root.addEventListener('pointerup',e=>{
 if(!swipe)return;
 const [x,y]=swipe;
 const dx=e.clientX-x,dy=e.clientY-y;
 swipe=null;
 if(Math.abs(dx)>42&&Math.abs(dx)>1.4*Math.abs(dy))showSlide(selectedSlide+(dx<0?1:-1));
});
dialog.addEventListener('click',e=>{if(e.target.closest('[data-close]'))dialog.close();});
root.innerHTML=sceneA();

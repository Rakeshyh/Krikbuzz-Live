const CACHE='krikbuzz-v2';
const ASSETS=['/','/app.css','/app.js','/ground.webp','/india.svg','/australia.svg','/logo.svg',
 '/Inter_400Regular.ttf','/Inter_700Bold.ttf','/manifest.webmanifest','/icon-192.png','/icon-512.png'];
self.addEventListener('install',e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(ASSETS)).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil((async()=>{
 for(const k of await caches.keys())if(k.startsWith('krikbuzz-')&&k!==CACHE)await caches.delete(k);
 await self.clients.claim();
})()));
self.addEventListener('fetch',e=>{
 const url=new URL(e.request.url);
 if(url.origin!==location.origin||e.request.method!=='GET'||!ASSETS.includes(url.pathname))return;
 // Never cache sessions, chat, predictions or API responses.
 e.respondWith((async()=>{
  const c=await caches.open(CACHE);
  try{
   const r=await fetch(e.request);
   if(!r.ok)throw Error();
   await c.put(url.pathname,r.clone());
   return r;
  }catch{return await c.match(url.pathname)||Response.error()}
 })());
});
self.addEventListener('notificationclick',e=>{
 e.notification.close();
 e.waitUntil(self.clients.matchAll({type:'window'}).then(list=>list[0]?.focus()||self.clients.openWindow('/')));
});

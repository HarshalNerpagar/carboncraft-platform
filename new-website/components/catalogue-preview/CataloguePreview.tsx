'use client';
/* eslint-disable @next/next/no-img-element */
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import Link from 'next/link';
import data from './catalogue.json';
import './catalogue-preview.css';

type Design = typeof data.designs[number];
const COLLECTION_PREVIEW_COUNT = 14;
const ASSETS = '/catalogue-preview-assets/';
const STRIP_SCROLL_KEY = 'carboncraft-catalogue-category-scroll-v1';
const SAVED_KEY = 'carboncraft-catalogue-preview-favourites-v1';
const shortNames: Record<string,string> = {prestige:'Prestige',signature:'Signatures',zodiac:'Zodiac',motorsport:'Motorsport',markets:'Crypto & trading',devotion:'Devotion',travel:'Travel',professions:'Professions',art:'Art & play',meaning:'Meaning','sport-music':'Sport & music',nature:'Nature',heritage:'Heritage'};
const styles: Record<string,string> = {minimal:'Clean & minimal',detailed:'Detailed engraving',bold:'Bold & graphic',playful:'Playful & illustrated'};
const byId = (id: string | null) => data.designs.find(d => d.id === id);
const finishOf = (id: string) => data.finishes.find(f => f.id === id)!;
const collectionOf = (id: string) => data.collections.find(c => c.id === id)!;
const asset = (path: string) => ASSETS + path;
function SymbolImage({id}: {id:string}) { return <img className="category-art" src={`${ASSETS}categories/${id}.webp`} width="160" height="160" alt="" loading="lazy" />; }
function Heart() { return <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z" /></svg>; }
function SearchIcon() { return <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg>; }
function Chevron() { return <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m7 10 5 5 5-5"/></svg>; }

function DesignCard({design:d,eager=false,saved,onSave,productBase}: {productBase:string;design:Design;eager?:boolean;saved:string[];onSave:(d:Design)=>void}) {
    return <article className="design-card" data-id={d.id}>
      <a className="card-visual" href={`${productBase}/${d.id.toLowerCase()}`} aria-label={`View ${d.name}`}><span className="front-frame"><img src={asset(d.thumb)} width="600" height="780" loading={eager?'eager':'lazy'} decoding="async" alt={`${d.name} — ${finishOf(d.finish).description}`}/></span></a>
      <button className="save-button" onClick={() => onSave(d)} aria-pressed={saved.includes(d.id)} aria-label={`${saved.includes(d.id)?'Unsave':'Save'} ${d.name}`}><Heart/></button>
      <div className="card-info"><div><a className="card-name" href={`${productBase}/${d.id.toLowerCase()}`}>{d.name}</a></div></div>
    </article>;
  }

export default function CataloguePreview({collection,basePath = '/catalogue-preview',productBase = '/catalogue-preview/design'}: {collection:string;basePath?:string;productBase?:string}) {
  const BASE = basePath;
  const [query,setQuery] = useState('');
  const [finish,setFinish] = useState('all');
  const [style,setStyle] = useState('all');
  const [sort,setSort] = useState('recommended');
  const [savedOnly,setSavedOnly] = useState(false);
  const [saved,setSaved] = useState<string[]>([]);
  const [ready,setReady] = useState(false);
  const [visible,setVisible] = useState(12);
  const [searchOpen,setSearchOpen] = useState(false);
  const [sheet,setSheet] = useState<'categories'|'filters'>('categories');
  const [toast,setToast] = useState('');
  const root = useRef<HTMLElement>(null);
  const browse = useRef<HTMLDialogElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const strip = useRef<HTMLDivElement>(null);

  // Category routes remount their results. Restore the strip before paint so
  // changing categories or using Back never snaps it to the first tile.
  useLayoutEffect(() => {
    try { if (strip.current) strip.current.scrollLeft = Number(sessionStorage.getItem(STRIP_SCROLL_KEY) || 0); } catch { /* Private browsing may block storage. */ }
  }, []);
  function rememberStrip() {
    try { if (strip.current) sessionStorage.setItem(STRIP_SCROLL_KEY, String(strip.current.scrollLeft)); } catch { /* Navigation still works without storage. */ }
  }


  useEffect(() => {
    const readSaved = () => { try { const values = JSON.parse(localStorage.getItem(SAVED_KEY) || '[]'); setSaved(Array.isArray(values) ? values.filter(id => typeof id === 'string' && byId(id)) : []); } catch { /* Storage can be disabled. */ } };
    const readURL = () => {
      const p = new URLSearchParams(location.search);
      setQuery((p.get('q') || '').slice(0,150));
      setFinish(data.finishes.some(f => f.id === p.get('finish')) ? p.get('finish')! : 'all');
      setStyle(styles[p.get('style') || ''] ? p.get('style')! : 'all');
      setSort(['az','za'].includes(p.get('sort') || '') ? p.get('sort')! : 'recommended');
      setSavedOnly(p.get('view') === 'saved');
      const design = byId(p.get('design'));
      if (design) location.replace(`${productBase}/${design.id.toLowerCase()}`);
      setSearchOpen(Boolean(p.get('q')));
    };
    // Synchronise browser-only storage and URL after server hydration.
    const frame = requestAnimationFrame(() => { readSaved(); readURL(); setReady(true); });
    const onStorage = (e: StorageEvent) => { if (e.key === SAVED_KEY) readSaved(); };
    window.addEventListener('storage',onStorage); window.addEventListener('popstate',readURL);
    return () => { cancelAnimationFrame(frame); window.removeEventListener('storage',onStorage); window.removeEventListener('popstate',readURL); };
  },[productBase]);
  useEffect(() => {
    if (!ready) return;
    const u = new URL(location.href);
    const params: Record<string,string> = {q:query,finish:finish === 'all'?'':finish,style:style === 'all'?'':style,sort:sort === 'recommended'?'':sort,view:savedOnly?'saved':''};
    Object.entries(params).forEach(([k,v]) => v ? u.searchParams.set(k,v) : u.searchParams.delete(k));
    history.replaceState(history.state,'',u);
  },[query,finish,style,sort,savedOnly,ready]);
  useEffect(() => { if (!toast) return; const timer = setTimeout(() => setToast(''),2200); return () => clearTimeout(timer); },[toast]);
  useEffect(() => {
    const header = document.querySelector('header'); if (!header) return;
    const observer = new ResizeObserver(() => root.current?.style.setProperty('--header-height',`${header.getBoundingClientRect().height}px`));
    observer.observe(header); return () => observer.disconnect();
  },[]);

  function toggleSave(d: Design) {
    const next = saved.includes(d.id) ? saved.filter(id => id !== d.id) : [...saved,d.id];
    setSaved(next); let persisted = true;
    try { localStorage.setItem(SAVED_KEY,JSON.stringify(next)); } catch { persisted = false; }
    setToast(next.includes(d.id) ? (persisted?'Saved to your favourites':'Saved for this visit') : 'Removed from favourites');
  }
  function openSearch() { setSearchOpen(true); requestAnimationFrame(() => {search.current?.scrollIntoView({block:'center'});search.current?.focus();}); }
  function closeSearch() { setSearchOpen(false); setQuery(''); root.current?.querySelector<HTMLButtonElement>('.search-toggle')?.focus(); }
  function openSheet(kind: 'categories'|'filters') { setSheet(kind); browse.current?.showModal(); }
  function resetFilters() { setFinish('all'); setStyle('all'); setQuery(''); setSort('recommended'); setSavedOnly(false); setVisible(12); }
  function navigateCategory(id: string) {
    rememberStrip(); browse.current?.close();
    setQuery(''); setSearchOpen(false); setSavedOnly(false); setSort('recommended'); setVisible(12);
    if (id === 'all') resetFilters();
  }
  function navigateToAll(event: {preventDefault:()=>void}) {
    // Same-page filtering is local state. Avoid a concurrent router transition
    // restoring the old search parameters after the filter state has been cleared.
    if (collection === 'all') event.preventDefault();
    navigateCategory('all');
  }
  function categoryHref(id: string) {
    if (id === 'all') return BASE;
    const p = new URLSearchParams(); if (finish !== 'all') p.set('finish',finish); if(style !== 'all') p.set('style',style);
    return `${BASE}${id === 'all' ? '/' : '/'+id}${p.size ? '?'+p.toString() : ''}`;
  }
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const found = data.designs.filter(d => (collection === 'all' || d.collection === collection) && (finish === 'all' || d.finish === finish) && (style === 'all' || d.style.includes(style)) && (!savedOnly || saved.includes(d.id)) && words.every(w => (d.search+' '+d.id).toLowerCase().includes(w))).sort((a,b) => sort === 'az' ? a.name.localeCompare(b.name) : sort === 'za' ? b.name.localeCompare(a.name) : a.rank-b.rank);
  const grouped = collection === 'all' && !query && !savedOnly && sort === 'recommended';
  const countFilters = Number(finish !== 'all') + Number(style !== 'all');
  const allCollectionsActive = collection === 'all' && !query && !savedOnly && !countFilters && sort === 'recommended';

  return <main className="cc-preview" ref={root}>
    <section className="intro wrap"><div className="intro-copy"><h1>Yours is in here.</h1><p>{data.count} designs. Find the one that feels like you.</p></div><button className="search-toggle" onClick={searchOpen?closeSearch:openSearch} aria-label={searchOpen?'Close search':'Open search'} aria-expanded={searchOpen} aria-controls="catalogue-search"><SearchIcon/><span>Search</span></button>{searchOpen && <form id="catalogue-search" role="search" onSubmit={e => {e.preventDefault(); search.current?.blur(); document.getElementById('catalogue')?.scrollIntoView({block:'start'});}} onKeyDown={e => {if(e.key === 'Escape') closeSearch();}}><label className="search"><SearchIcon/><input ref={search} type="search" value={query} onChange={e => {setQuery(e.target.value);setVisible(12);}} placeholder="Search designs, interests, names…" aria-label="Search designs" maxLength={150}/><button type="button" onClick={closeSearch} aria-label="Close search field">×</button></label></form>}</section>
    <section className="category-index wrap" aria-labelledby="category-title"><div className="small-heading"><h2 id="category-title">Explore by category</h2><button className="text-button" onClick={() => openSheet('categories')}>See all 13</button></div><div className="category-strip" ref={strip} onScroll={rememberStrip}><Link prefetch={false} scroll={false} onNavigate={navigateToAll} className="category-tile all-collections-tile" href={categoryHref('all')} aria-current={allCollectionsActive ? 'page' : undefined} aria-label="Explore all collections"><SymbolImage id="all"/><span>All collections</span></Link>{data.collections.map(c => <Link prefetch={false} scroll={false} onNavigate={() => navigateCategory(c.id)} key={c.id} className="category-tile" href={categoryHref(c.id)} aria-current={collection === c.id ? 'page':undefined}><SymbolImage id={c.id}/><span>{shortNames[c.id]}</span></Link>)}</div></section>
    <div className="browse-bar"><div className="browse-inner wrap"><button className="category-control" onClick={() => openSheet('categories')}><span>{collection === 'all'?'All categories':shortNames[collection]}</span><Chevron/></button><div className="bar-spacer"/><button className="icon-button saved-control" onClick={() => {setSavedOnly(!savedOnly);setVisible(12);}} aria-label={`View ${saved.length} saved designs`} aria-pressed={savedOnly}><Heart/><span className="saved-count">{saved.length}</span></button></div></div>
    <section id="catalogue" className="wrap catalogue" aria-label="Design collections">
      {(countFilters > 0 || query || savedOnly) && <div className="active-filters">{finish !== 'all' && <button className="active-chip" onClick={() => setFinish('all')}>{finishOf(finish).name} ×</button>}{style !== 'all' && <button className="active-chip" onClick={() => setStyle('all')}>{styles[style]} ×</button>}{query && <button className="active-chip" onClick={() => setQuery('')}>{query} ×</button>}{savedOnly && <button className="active-chip" onClick={() => setSavedOnly(false)}>Saved designs ×</button>}</div>}
      {!found.length ? <div className="empty"><h2>{savedOnly?'Keep the ones you love.':'No designs found.'}</h2><p>{savedOnly?'Tap the heart on a design to save it here.':'Try another search or fewer filters.'}</p><button className="primary-button" onClick={resetFilters}>Reset filters</button><a className="back-button" href={BASE+'/'}>All collections</a></div> : grouped ? data.collections.map((c,ci) => {
        const designs = found.filter(d => d.collection === c.id); if (!designs.length) return null;
        return <section key={c.id} className="collection-section" aria-labelledby={`heading-${c.id}`}><div className="collection-heading"><div><h2 id={`heading-${c.id}`}>{c.name} <small>{designs.length}</small></h2><p>{c.description}</p></div></div><div className="rail" tabIndex={0} aria-label={`${c.name} designs, swipe to explore`} onKeyDown={e => {if(e.target === e.currentTarget && ['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();e.currentTarget.scrollBy({left:e.currentTarget.clientWidth*(e.key==='ArrowLeft'?-1:1),behavior:'smooth'});}}}>{designs.slice(0,COLLECTION_PREVIEW_COUNT).map((d,i) => <DesignCard productBase={productBase} key={d.id} design={d} saved={saved} onSave={toggleSave} eager={ci === 0 && i === 0}/>)}<Link prefetch={false} onNavigate={() => navigateCategory(c.id)} className="see-more-card" href={categoryHref(c.id)} aria-label={`See more ${c.name} designs`}><div className="see-more-art"><span className="see-more-label">See more</span></div></Link></div></section>;
      }) : <><a className="back-button" href={BASE+'/'}>← All collections</a><div className="results-heading"><div><h2>{query?'Search results':savedOnly?'Your saved designs':collection === 'all'?'All designs':collectionOf(collection).name}</h2><p>{found.length} designs</p></div><button className="text-button" onClick={() => openSheet('filters')}>Sort / filter</button></div><div className="design-grid">{found.slice(0,visible).map((d,i) => <DesignCard productBase={productBase} key={d.id} design={d} saved={saved} onSave={toggleSave} eager={i===0}/>)}</div><div className="more"><p>Showing {Math.min(visible,found.length)} of {found.length} designs</p>{visible < found.length && <button className="outline-button" onClick={() => setVisible(visible+12)}>Show more designs ↓</button>}</div></>}
      <p className="sr-only" role="status" aria-live="polite">{found.length} matching designs</p>
    </section>
    <section className="custom-note wrap"><div><h2>Something only you could carry.</h2><p>Your signature, a meaningful date, an idea of your own.</p></div><a className="outline-button" href={basePath.startsWith("/ae/") ? "/ae/custom" : "/custom"}>Design your own</a></section>
    <dialog ref={browse} className="sheet" aria-labelledby="sheet-title"><div className="sheet-heading"><h2 id="sheet-title">{sheet === 'categories'?'Explore categories':'Finish & style'}</h2><button className="icon-button" onClick={() => browse.current?.close()} aria-label="Close filters">×</button></div>{sheet === 'categories' ? <div className="category-list"><Link prefetch={false} scroll={false} onNavigate={navigateToAll} className={`category-row all-collections-row ${allCollectionsActive ? 'selected' : ''}`} href={categoryHref('all')} aria-current={allCollectionsActive ? 'page' : undefined}><SymbolImage id="all"/><span>All collections</span><small>{data.count}</small></Link>{data.collections.map(c => <Link prefetch={false} scroll={false} onNavigate={() => navigateCategory(c.id)} key={c.id} className={`category-row ${collection === c.id?'selected':''}`} href={categoryHref(c.id)}><SymbolImage id={c.id}/>{c.name}<small>{c.count}</small></Link>)}</div> : <><fieldset className="filter-section"><legend>Card finish</legend><p>Show designs pictured in your favourite finish.</p>{[{id:'all',name:'All finishes'},...data.finishes].map(f => <label className="filter-option" key={f.id}><input type="radio" name="finish" checked={finish === f.id} onChange={() => {setFinish(f.id);setVisible(12);}}/>{f.id !== 'all' && <span className={`swatch ${f.id}`}/>} {f.name}</label>)}</fieldset><fieldset className="filter-section"><legend>Artwork style</legend>{Object.entries({all:'All styles',...styles}).map(([id,label]) => <label className="filter-option" key={id}><input type="radio" name="style" checked={style === id} onChange={() => {setStyle(id);setVisible(12);}}/>{label}</label>)}</fieldset><label className="sort-control">Sort by<select value={sort} onChange={e => setSort(e.target.value)}><option value="recommended">Recommended</option><option value="az">Name: A–Z</option><option value="za">Name: Z–A</option></select></label><div className="sheet-bottom"><button className="text-button" onClick={resetFilters}>Reset filters</button><button className="primary-button" onClick={() => browse.current?.close()}>Show {found.length} designs</button></div></>}</dialog>
    <div className={`toast ${toast?'show':''}`} role="status" aria-live="polite">{toast}</div>
  </main>;
}

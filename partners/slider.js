/*
 * Partnerslider
 * Zet op een pagina:
 *   <link rel="stylesheet" href="…/partners/slider.css">
 *   <div class="partner-slider" data-plaatsing="blog"></div>
 *   <script src="…/partners/slider.js" defer></script>
 * Voor de zijbalk: <div class="partner-slider" data-plaatsing="zijbalk" data-weergave="verticaal"></div>
 * De partners komen uit partners.json naast dit script.
 * Op mobiel en tablet (smaller dan 1024 px) zet het script in lange artikelen zelf nog een slider halverwege de
 * tekst en een onderaan, vlak boven de footer, zodat wie doorscrolt de partners nog eens ziet.
 */
(function () {
  var script = document.currentScript;
  var basis = new URL('.', script.src);
  var WISSEL_MS = 4000;

  function vandaag() {
    return new Date().toISOString().slice(0, 10);
  }

  // Met onderwerpen (bijvoorbeeld ["sportschool"], het pakket Uitgelicht) alleen in sliders met dat data-onderwerp;
  // zonder onderwerpen (Partner) overal waar de plaatsing klopt.
  function isActief(p, plaatsing, onderwerp) {
    if (p.onderwerpen && p.onderwerpen.length && p.onderwerpen.indexOf(onderwerp) === -1) return false;
    var d = vandaag();
    if (p.start && d < p.start) return false;
    if (p.eind && d > p.eind) return false;
    var pl = p.plaatsingen || ['alle'];
    return pl.indexOf('alle') !== -1 || pl.indexOf(plaatsing) !== -1;
  }

  // Gewogen husselen: partners met een hoger gewicht komen vaker vooraan
  function hussel(lijst) {
    return lijst
      .map(function (p) { return { p: p, s: Math.pow(Math.random(), 1 / (p.gewicht || 1)) }; })
      .sort(function (a, b) { return b.s - a.s; })
      .map(function (x) { return x.p; });
  }

  function isVerticaal(el) {
    return el.getAttribute('data-weergave') === 'verticaal';
  }

  function perKeer(el) {
    if (isVerticaal(el)) return parseInt(el.getAttribute('data-per-keer'), 10) || 2;
    return window.matchMedia('(max-width: 600px)').matches ? 1 : 3;
  }

  function isZichtbaar(el) {
    return el.offsetParent !== null;
  }

  function meld(actie, p, positie) {
    if (typeof window.gtag === 'function') {
      var gegevens = { partner: p.id, partner_naam: p.naam };
      if (positie) gegevens.partner_positie = positie;
      window.gtag('event', actie, gegevens);
    }
  }

  // Staan er meerdere sliders tegelijk in beeld (tekst + zijbalk op desktop),
  // dan krijgt elke slider andere partners, zodat niemand hetzelfde logo twee keer ziet.
  function verdeel(sliders, partners) {
    var zichtbaar = sliders.filter(isZichtbaar);
    var lijsten = sliders.map(function () { return []; });
    var beurt = 0;
    hussel(partners).forEach(function (p) {
      if (zichtbaar.length < 2) {
        sliders.forEach(function (el, i) {
          if (isActief(p, el.getAttribute('data-plaatsing') || 'alle', el.getAttribute('data-onderwerp'))) lijsten[i].push(p);
        });
        return;
      }
      for (var k = 0; k < zichtbaar.length; k++) {
        var el = zichtbaar[(beurt + k) % zichtbaar.length];
        if (isActief(p, el.getAttribute('data-plaatsing') || 'alle', el.getAttribute('data-onderwerp'))) {
          lijsten[sliders.indexOf(el)].push(p);
          beurt = (beurt + k + 1) % zichtbaar.length;
          return;
        }
      }
    });
    return lijsten;
  }

  function bouw(el, lijst) {
    if (!lijst.length) { el.hidden = true; return; }
    var verticaal = isVerticaal(el);
    if (verticaal) el.classList.add('partner-slider--verticaal');

    el.innerHTML =
      '<p class="partner-slider__label">Partners</p>' +
      '<div class="partner-slider__venster"><div class="partner-slider__rij"></div></div>' +
      '<div class="partner-slider__stippen"></div>';
    var rij = el.querySelector('.partner-slider__rij');
    var stippen = el.querySelector('.partner-slider__stippen');

    lijst.forEach(function (p) {
      var item = document.createElement('div');
      item.className = 'partner-slider__item';
      var a = document.createElement('a');
      a.href = p.url;
      a.rel = 'sponsored noopener';
      a.target = '_blank';
      if (p.achtergrond) a.style.background = p.achtergrond;
      a.addEventListener('click', function () { meld('partner_klik', p); });
      var img = document.createElement('img');
      img.src = new URL(p.afbeelding, basis).href;
      img.alt = p.naam;
      // Niet lazy: banners buiten beeld moeten al geladen zijn als ze inschuiven
      img.decoding = 'async';
      a.appendChild(img);
      item.appendChild(a);
      rij.appendChild(item);
    });

    var stap = 0;
    var timer = null;

    function aantalStappen() {
      return Math.max(1, lijst.length - perKeer(el) + 1);
    }

    function teken() {
      var n = perKeer(el);
      el.style.setProperty('--per-keer', n);
      if (stap >= aantalStappen()) stap = 0;
      rij.style.transform = verticaal
        ? 'translateY(calc(' + (-stap) + ' * var(--item-hoogte)))'
        : 'translateX(' + (-stap * 100 / n) + '%)';
      stippen.innerHTML = '';
      if (aantalStappen() > 1) {
        for (var i = 0; i < aantalStappen(); i++) {
          var b = document.createElement('button');
          b.type = 'button';
          b.setAttribute('aria-label', 'Toon partner ' + (i + 1));
          if (i === stap) b.setAttribute('aria-current', 'true');
          b.addEventListener('click', (function (j) { return function () { stap = j; teken(); }; })(i));
          stippen.appendChild(b);
        }
      }
    }

    function start() {
      stop();
      if (aantalStappen() < 2) return;
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
      timer = setInterval(function () { stap = (stap + 1) % aantalStappen(); teken(); }, WISSEL_MS);
    }
    function stop() { if (timer) clearInterval(timer); timer = null; }

    el.addEventListener('mouseenter', stop);
    el.addEventListener('mouseleave', start);
    el.addEventListener('focusin', stop);
    el.addEventListener('focusout', start);
    window.addEventListener('resize', teken);

    teken();
    start();
    var positie = el.getAttribute('data-herhaling');
    if (!positie) {
      if (isZichtbaar(el)) lijst.forEach(function (p) { meld('partner_vertoning', p); });
    } else if ('IntersectionObserver' in window) {
      // Een herhaling staat verderop: pas als vertoning tellen als hij echt in beeld komt
      var kijker = new IntersectionObserver(function (items) {
        if (!items[0].isIntersecting) return;
        kijker.disconnect();
        lijst.forEach(function (p) { meld('partner_vertoning', p, positie); });
      }, { threshold: 0.5 });
      kijker.observe(el);
    }
  }

  // ---------- Herhalingen op mobiel ----------
  var MOBIEL = '(max-width: 1023px)';

  function topVan(el) {
    return el.getBoundingClientRect().top + window.pageYOffset;
  }

  function maakHerhaling(bron, positie) {
    var el = document.createElement('div');
    el.className = 'partner-slider partner-slider--herhaling';
    el.setAttribute('data-plaatsing', (bron && bron.getAttribute('data-plaatsing')) || 'blog');
    if (bron && bron.getAttribute('data-onderwerp')) el.setAttribute('data-onderwerp', bron.getAttribute('data-onderwerp'));
    el.setAttribute('data-herhaling', positie);
    return el;
  }

  // Alleen in artikelen, alleen op mobiel, en alleen als de pagina lang genoeg is om er een tweede of derde slider
  // te verdragen. Halverwege komt hij boven een tussenkop, nooit midden in een alinea, samenvatting of FAQ.
  function zetHerhalingen() {
    if (!window.matchMedia(MOBIEL).matches) return;
    var artikel = document.querySelector('article.artikel');
    var main = artikel && artikel.closest('main');
    if (!main) return;
    var scherm = window.innerHeight || 700;
    var bron = artikel.querySelector('.partner-slider[data-plaatsing="blog"]');
    var vanaf = bron ? topVan(bron) : topVan(artikel);
    var eindArtikel = topVan(artikel) + artikel.offsetHeight;

    if (eindArtikel - vanaf > 3 * scherm) {
      var midden = (vanaf + eindArtikel) / 2;
      var beste = null, afstand = Infinity;
      Array.prototype.forEach.call(artikel.querySelectorAll('h2'), function (h) {
        if (h.closest('aside, section, .samenvatting, .gidstip')) return;
        var y = topVan(h);
        if (y - vanaf < 1.5 * scherm || eindArtikel - y < scherm) return;
        if (Math.abs(y - midden) < afstand) { afstand = Math.abs(y - midden); beste = h; }
      });
      if (beste) beste.parentNode.insertBefore(maakHerhaling(bron, 'midden'), beste);
    }

    var eindMain = topVan(main) + main.offsetHeight;
    if (eindMain - vanaf > 2 * scherm) {
      var onder = maakHerhaling(bron, 'onder');
      // Als laatste blok in de pagina, dus na de zijbalk en 'Meer lezen' en vlak boven de footer
      var houder = main.querySelector(':scope > .container') || main;
      houder.appendChild(onder);
    }
  }

  function init() {
    try { zetHerhalingen(); } catch (e) { /* zonder herhalingen werkt de rest gewoon */ }
    var alle = Array.prototype.slice.call(document.querySelectorAll('.partner-slider'));
    if (!alle.length) return;
    var sliders = alle.filter(function (el) { return !el.hasAttribute('data-herhaling'); });
    var herhalingen = alle.filter(function (el) { return el.hasAttribute('data-herhaling'); });
    fetch(new URL('partners.json', basis), { cache: 'no-cache' })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        var partners = data.partners || [];
        var lijsten = verdeel(sliders, partners);
        sliders.forEach(function (el, i) { bouw(el, lijsten[i]); });
        // Herhalingen krijgen alle partners, opnieuw gehusseld, zodat ze met een andere partner beginnen
        herhalingen.forEach(function (el) {
          bouw(el, hussel(partners).filter(function (p) {
            return isActief(p, el.getAttribute('data-plaatsing') || 'alle', el.getAttribute('data-onderwerp'));
          }));
        });
      })
      .catch(function () {
        alle.forEach(function (el) { el.hidden = true; });
      });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();

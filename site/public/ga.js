// unbubble.my site analytics (GA4 G-ER7QBDQT59). Website only: the Unbubble
// app itself sends nothing. Skipped for Global Privacy Control, Do Not Track,
// automated browsers and non-production hosts; no Google signals or ad
// personalization. AI-assistant visits are tagged so GA4 files them under its
// AI Assistant channel.
(function () {
  var ID = 'G-ER7QBDQT59'
  var n = navigator
  if (n.webdriver || n.globalPrivacyControl === true || n.doNotTrack === '1' || window.doNotTrack === '1') return
  if (['unbubble.my', 'www.unbubble.my'].indexOf(location.hostname) < 0) return
  window.dataLayer = window.dataLayer || []
  function gtag() { window.dataLayer.push(arguments) }
  window.gtag = gtag
  var cfg = { allow_google_signals: false, allow_ad_personalization_signals: false }
  try {
    var ai = ['chatgpt.com', 'chat.openai.com', 'perplexity.ai', 'claude.ai', 'gemini.google.com', 'copilot.microsoft.com', 'copilot.com', 'meta.ai', 'grok.com', 'chat.deepseek.com']
    var src = (new URLSearchParams(location.search).get('utm_source') || '').toLowerCase()
    var ref = document.referrer ? new URL(document.referrer).hostname.replace(/^www\./, '') : ''
    var hit = ai.indexOf(src) >= 0 ? src : ai.indexOf(ref) >= 0 ? ref : ''
    if (hit) { cfg.campaign_source = hit; cfg.campaign_medium = 'ai-assistant' }
  } catch (e) {}
  gtag('consent', 'default', { ad_storage: 'denied', ad_user_data: 'denied', ad_personalization: 'denied', analytics_storage: 'granted' })
  gtag('js', new Date())
  gtag('config', ID, cfg)
  var s = document.createElement('script')
  s.async = true
  s.src = 'https://www.googletagmanager.com/gtag/js?id=' + ID
  document.head.appendChild(s)
  document.addEventListener('click', function (e) {
    var a = e.target && e.target.closest ? e.target.closest('a[href]') : null
    if (!a) return
    var url
    try { url = new URL(a.href, location.href) } catch (err) { return }
    if (url.hostname === 'apps.apple.com') gtag('event', 'app_store_click', { link_url: url.origin + url.pathname, link_campaign: url.searchParams.get('ct') || '', page_path: location.pathname })
    else if (/(^|\.)(thegreymirror\.com|textimony\.io|lect\.app|wentropylabs\.com)$/.test(url.hostname)) gtag('event', 'cross_product_click', { link_domain: url.hostname, page_path: location.pathname })
    else if (url.hostname === 'github.com') gtag('event', 'source_code_click', { page_path: location.pathname })
  }, true)
})()

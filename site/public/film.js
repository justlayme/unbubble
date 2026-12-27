// The Unbubble film. Without this script the poster is a plain link to the video.
// data-film="auto" plays it silently while it is on screen (it is told in captions);
// a tap starts it over with sound. Off for reduced motion and data saver, and on anything
// without a mouse: Safari doesn't tell a page it is on a cellular plan, so a phone or tablet
// never fetches the video before a tap.
(function () {
  var calm = matchMedia('(prefers-reduced-motion: reduce)').matches || !matchMedia('(hover: hover) and (pointer: fine)').matches ||
    (navigator.connection && (navigator.connection.saveData || navigator.connection.type === 'cellular'))
  document.querySelectorAll('.film[data-film]').forEach(function (fig) {
    var link = fig.querySelector('a'), label = fig.querySelector('.film-play'), stop, v
    if (matchMedia('(max-width: 600px)').matches) link.href = link.dataset.tall
    function make() {
      v = document.createElement('video')
      v.src = link.href
      v.playsInline = true
      v.setAttribute('playsinline', '')
      v.setAttribute('aria-label', 'Free Your Texts, a 30 second film about Unbubble')
      return v
    }
    link.addEventListener('click', function (e) {
      if (e.metaKey || e.ctrlKey || e.shiftKey) return
      e.preventDefault()
      if (stop) stop()
      if (!v) make()
      v.loop = false
      v.muted = false
      v.controls = true
      v.currentTime = 0
      link.replaceWith(v)
      v.play().catch(function () {})
      v.focus()
      if (window.gtag) gtag('event', 'film_play', { page_path: location.pathname })
      v.addEventListener('ended', function () { if (window.gtag) gtag('event', 'film_complete', { page_path: location.pathname }) }, { once: true })
    })
    if (fig.dataset.film !== 'auto' || calm || !window.IntersectionObserver) return
    var held = false, pause = document.createElement('button')
    pause.type = 'button'
    pause.className = 'film-pause mono'
    pause.textContent = 'Pause'
    pause.addEventListener('click', function () {
      held = !held
      pause.textContent = held ? 'Resume' : 'Pause'
      held ? v.pause() : v.play().catch(function () {})
    })
    var io = new IntersectionObserver(function (es) {
      var on = es[es.length - 1].isIntersecting
      if (!on) { if (v) v.pause(); return }
      if (held) return
      if (!v) {
        make()
        v.muted = true
        v.loop = true
        v.setAttribute('aria-hidden', 'true')
        v.addEventListener('playing', function () {
          if (!v.muted) return
          v.classList.add('on')
          label.textContent = 'Play with sound'
          fig.appendChild(pause)
        }, { once: true })
        link.insertBefore(v, label)
      }
      v.play().catch(function () {})
    }, { threshold: .5 })
    io.observe(fig)
    stop = function () { io.disconnect(); pause.remove(); if (v) { v.removeAttribute('aria-hidden'); v.classList.remove('on') } }
  })
})()

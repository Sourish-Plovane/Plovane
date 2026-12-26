/*
Input: the top bar of index.html
Output: the bar on one row with its labels when it fits, else with icons, else on two or three rows
Processing: Tries each step from the roomiest and keeps the first that fits, again whenever the window or a part of the bar changes size; the board's own tools wait while a file is open over the board
Changed by: Claude Code
Date: 2026-12-26
*/
(() => {
  const bar = document.querySelector('.topbar')
  if (!bar) return
  const page = document.documentElement, tools = bar.querySelector('.board-tools')
  const STEPS = [{ rows: 1 }, { rows: 1, short: true }, { rows: 2 }, { rows: 2, short: true }, { rows: 3, short: true }, { rows: 3, short: true, tiny: true }]

  /**
   * Input: step (object, one of STEPS)
   * Output: boolean
   * Processing: Draw the bar at that step; true when its groups need no more rows than the step gives and none ends outside the bar.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function fits(step) {
    bar.dataset.rows = step.rows
    bar.toggleAttribute('data-short', !!step.short)
    bar.toggleAttribute('data-tiny', !!step.tiny)
    const groups = [...bar.children].filter(n => n.offsetHeight), edge = bar.getBoundingClientRect().right
    return new Set(groups.map(n => n.offsetTop)).size <= step.rows && groups.every(n => n.getBoundingClientRect().right <= edge)
  }

  /**
   * Input: none
   * Output: void
   * Processing: Take the first step that fits (the last one when none does). The bar's height follows its rows; when that changed, everything placed by the size of the board is told, as for a window that changed size.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function fit() {
    const step = STEPS.find(fits) || STEPS.at(-1), rows = String(step.rows)
    if (page.dataset.topRows === rows) return
    const first = !page.dataset.topRows
    page.dataset.topRows = rows
    if (!first) window.dispatchEvent(new Event('resize'))
  }

  /**
   * Input: none
   * Output: void
   * Processing: Switch the board's tools off while a file is open for editing or reading over the whole board, and on again after.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function rest() {
    const away = ['wb-editing', 'cv-reading'].some(c => document.body.classList.contains(c))
    if (tools && tools.inert !== away) tools.inert = away
  }

  const watch = new ResizeObserver(fit) // it reports only a size that is really new, so fitting does not start itself again
  for (const n of [bar, ...bar.children]) watch.observe(n)
  window.addEventListener('resize', fit, true) // before the board measures its room
  new MutationObserver(rest).observe(document.body, { attributes: true, attributeFilter: ['class'] })
  fit()
  rest()
})()

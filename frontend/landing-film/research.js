/*
Input: The loaded Research page, and clicks on its menu button
Output: The phone menu opened or closed, and the current year in the footer
Processing: Toggles the same menu classes as the landing page; writes this year into #year
Changed by: Claude Code
Date: 2026-12-23
*/

const nav = document.getElementById('nav');
const links = document.getElementById('nav-links');
const toggle = document.querySelector('.nav-toggle');

/**
 * Input: open (boolean)
 * Output: None; the menu, its button and its label change
 * Processing: Shows or hides the phone menu and keeps the button's label and state in step
 * Changed by: Claude Code
 * Date: 2026-12-23
 */
const setMenu = (open) => {
  links.classList.toggle('open', open);
  nav.classList.toggle('menu-open', open);
  toggle.setAttribute('aria-expanded', String(open));
  toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
};
toggle.addEventListener('click', () => setMenu(toggle.getAttribute('aria-expanded') !== 'true'));
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') setMenu(false); });

const year = document.getElementById('year');
if (year) year.textContent = String(new Date().getFullYear());

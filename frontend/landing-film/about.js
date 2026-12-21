/*
Input: The loaded About us page
Output: The current year in the footer
Processing: Writes this year into #year so the copyright line stays current
Changed by: Claude Code
Date: 2026-12-21
*/

const year = document.getElementById('year');
if (year) year.textContent = String(new Date().getFullYear());

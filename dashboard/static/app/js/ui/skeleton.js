// skeleton.js - pulsing pills while a card loads (plan 11.4)
export const skeleton = (n = 3) => '<div aria-hidden="true">' + '<div class="sk s"></div>' + '<div class="sk" style="margin-top:8px"></div>'.repeat(Math.max(0, n - 1)) + '</div>';

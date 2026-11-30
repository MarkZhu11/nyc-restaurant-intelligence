// Plain-language definitions for the terms the tools use (B6).
// Markup: <dfn class="term" data-term="nta">NTA</dfn>. enhanceTerms() turns each one into a
// keyboard-focusable term with a tooltip that screen readers announce as its description.

export const GLOSSARY = {
  camis: {
    term: "CAMIS",
    definition:
      "The NYC Health Department's ID for a food service permit. One restaurant location usually has one CAMIS; a new owner gets a new one.",
  },
  nta: {
    term: "NTA (neighborhood)",
    definition:
      "Neighborhood Tabulation Area: one of 262 neighborhood boundaries NYC City Planning drew for the 2020 Census. Parks, airports and cemeteries are separate NTAs.",
  },
  routine: {
    term: "Routine inspection",
    definition:
      "An unannounced cycle inspection, as opposed to a re-inspection, a complaint visit or a special program check. Grades come from routine inspections.",
  },
  critical: {
    term: "Critical violation",
    definition:
      "A violation the Health Department considers most likely to cause foodborne illness, such as food held at an unsafe temperature or signs of pests.",
  },
  c_range: {
    term: "C range",
    definition:
      "An inspection score of 28 points or more, the threshold for a C grade. Used here as the outcome the risk score is tested against.",
  },
  grade_pending: {
    term: "Grade pending",
    definition:
      "The restaurant is waiting for a re-inspection or contesting a result at a hearing. It can post a Grade Pending card meanwhile.",
  },
  evidence: {
    term: "Evidence level",
    definition:
      "How much inspection history stands behind a score. High: all four parts available and at least two routine inspections. Limited: too little history, so no band is shown.",
  },
  snapshot: {
    term: "Snapshot",
    definition:
      "A dated, validated copy of the city data. Every number on a page comes from the same snapshot, so results can be traced and reproduced.",
  },
  acs: {
    term: "ACS",
    definition:
      "American Community Survey 5-year estimates from the U.S. Census Bureau: population, income, renting, commuting and education by census tract.",
  },
  auc: {
    term: "AUC",
    definition:
      "How well a score ranks: the chance that a randomly chosen restaurant that later scored in the C range was ranked above one that did not. 0.5 is a coin flip, 1.0 is perfect.",
  },
  penetration: {
    term: "Penetration",
    definition:
      "The share of a neighborhood's restaurants that hold an active Dining Out NYC outdoor dining license.",
  },
  interval: {
    term: "95% interval",
    definition:
      "The range the true rate probably falls in, given how many restaurants there are. Small neighborhoods have wide intervals, so they are tiered cautiously.",
  },
  percentile: {
    term: "Percentile",
    definition:
      "Where a neighborhood sits among the 197 ranked ones on a factor: 0.9 means it is higher than about 90% of them (or lower, for factors where lower is better).",
  },
  peers: {
    term: "Similar neighborhoods",
    definition:
      "The 15 neighborhoods closest on income, poverty, renting, education, commuting and density. Ethnic composition is not used.",
  },
  supply_gap: {
    term: "Supply gap",
    definition:
      "A cuisine that similar neighborhoods have clearly more of per resident. It is a lead to check, not proof that customers want it.",
  },
  lodes: {
    term: "LODES",
    definition:
      "Census Bureau counts of jobs by workplace (LEHD Origin-Destination Employment Statistics). Used here as the number of people who work in a neighborhood.",
  },
};

let counter = 0;

export function glossaryEntry(key) {
  return GLOSSARY[key] ?? null;
}

export function enhanceTerms(root = document) {
  const terms = root.querySelectorAll("dfn.term[data-term]:not([data-term-ready])");
  for (const node of terms) {
    const entry = glossaryEntry(node.dataset.term);
    if (!entry) continue;
    counter += 1;
    const tip = node.ownerDocument.createElement("span");
    tip.className = "term-tip";
    tip.id = `term-tip-${counter}`;
    tip.setAttribute("role", "tooltip");
    tip.textContent = entry.definition;
    node.append(tip);
    node.tabIndex = 0;
    node.setAttribute("aria-describedby", tip.id);
    node.dataset.termReady = "true";
    node.addEventListener("keydown", (event) => {
      if (event.key === "Escape") node.blur();
    });
    // Keep the tooltip on screen: flip it to align right when it would overflow.
    const place = () => {
      tip.style.left = "0";
      tip.style.right = "auto";
      const view = node.ownerDocument.defaultView;
      if (tip.getBoundingClientRect().right > view.innerWidth - 8) {
        tip.style.left = "auto";
        tip.style.right = "0";
      }
    };
    node.addEventListener("mouseenter", place);
    node.addEventListener("focus", place);
  }
  return terms.length;
}

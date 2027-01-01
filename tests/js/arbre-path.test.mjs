// Le chemin de parenté rapporté à l'arbre dessiné (static/js/arbre/path.js).

import assert from "node:assert/strict";
import { test } from "node:test";

import { layoutTree } from "../../static/js/arbre/layout.js";
import { treePath } from "../../static/js/arbre/path.js";
import { blendedFamily, children, person } from "./family.mjs";

const family = blendedFamily();
const layout = layoutTree(family);
const pick = (list, ids) => list.filter((item) => ids.includes(item.id));

test("un chemin entier dans l'arbre", () => {
  const path = treePath(
    {
      chain: [{ persons: [12] }, { persons: [1] }, { persons: [2] }],
      persons: pick(family.persons, [12, 1, 2, 10, 3]),
      unions: pick(family.unions, [5, 3]),
      filiations: [...children(5, [12]), ...children(3, [1])],
    },
    layout,
  );
  assert.deepEqual([...path.persons], [12, 1, 2]);
  assert.deepEqual([...path.filiations], ["5-12", "3-1"]);
  assert.deepEqual(path.missing, []);
  assert.equal(path.cut, false);
});

test("des frères et sœurs : les parents accompagnent le chemin sans en être", () => {
  const path = treePath(
    {
      chain: [{ persons: [12] }, { persons: [1, 10] }, { persons: [13] }],
      persons: pick(family.persons, [12, 1, 10, 13]),
      unions: pick(family.unions, [5]),
      filiations: children(5, [12, 13]),
    },
    layout,
  );
  assert.deepEqual([...path.persons], [12, 13]);
  assert.deepEqual([...path.around], [1, 10]);
  assert.equal(path.cut, false);
});

test("un chemin qui sort de l'arbre nomme les absents", () => {
  const cousin = person(99);
  const path = treePath(
    {
      chain: [{ persons: [12] }, { persons: [99] }],
      persons: [...pick(family.persons, [12]), cousin],
      unions: [],
      filiations: children(50, [99]),
    },
    layout,
  );
  assert.deepEqual(path.missing, [cousin]);
  assert.equal(path.cut, true);
});

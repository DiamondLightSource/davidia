import { Vector3 } from 'three';

import OrientableSelection from './OrientableSelection';
import { polar } from './utils';
import type { SelectionBase } from './utils';

const ARM_DIRECTIONS: readonly [number, number][] = [
  [1, 0], // arm 0, coincident with the angle
  [0, 1], // arm 1, +pi/2
  [-1, 0], // arm 2, +pi
  [0, -1], // arm 3, +3pi/2
];

/** Class to select a cross */
export default class CrossSelection extends OrientableSelection {
  readonly _defaultColour = '#3d099c'; // Purple
  /** length of one arm */
  armLength: number;
  constructor(start: [number, number] = [0, 0], armLength = 1, angle = 0) {
    super(start, angle);
    this.armLength = armLength;
    this.colour = this._defaultColour;
  }

  _getArm(i: number): Vector3 {
    const [dx, dy] = ARM_DIRECTIONS[i];
    return new Vector3(dx * this.armLength, dy * this.armLength, 1)
      .applyMatrix3(this._transform)
      .add(this._vStart);
  }

  override getPoints(): Vector3[] {
    return [0, 1, 2, 3]
      .map((i) => this._getArm(i))
      .concat(this._vStart.clone());
  }

  override toString() {
    return `Cross: ${this.start.toString()}; ${this.armLength}; ${this.angle}`;
  }

  static clicks() {
    return [2, 2];
  }

  static override isShape(
    s: CrossSelection | SelectionBase
  ): s is CrossSelection {
    return 'armLength' in s;
  }

  _setFromPoints(points: Vector3[]) {
    const b = points[0];
    this.start = [b.x, b.y];
    this._vStart.x = b.x;
    this._vStart.y = b.y;
    const l = new Vector3().subVectors(points[1], b);
    const pl = polar(l);
    this.armLength = pl[0];
    this.setAngle(pl[1]);
  }

  static createFromPoints(points: Vector3[]) {
    const l = new CrossSelection();
    l._setFromPoints(points);
    return l;
  }

  static override createFromSelection(s: CrossSelection) {
    const l = new CrossSelection([...s.start], s.armLength, s.angle);
    l.setProperties(s);
    return l;
  }

  override onHandleChange(
    i: number,
    pos: [number | undefined, number | undefined]
  ) {
    const c = CrossSelection.createFromSelection(this);
    if (i === 4) {
      c.setStart(0, pos[0] ?? c.start[0]);
      c.setStart(1, pos[1] ?? c.start[1]);
      return c;
    }
    if (i < 0 || i > 3) {
      return c;
    }
    const e = this._getArm(i);
    const v = new Vector3(
      (pos[0] ?? e.x) - c.start[0],
      (pos[1] ?? e.y) - c.start[1]
    );
    const [length, angle] = polar(v);
    c.armLength = length;
    c.setAngle(angle - (i * Math.PI) / 2);
    return c;
  }
}

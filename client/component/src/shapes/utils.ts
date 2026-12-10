import { Matrix3, Vector3 } from 'three';
import { HANDLE_SIZE } from './DvdDragHandle';

const ARROW_SIZE = 10;
const ARROW_OFFSET = HANDLE_SIZE * 2 + 4;
const ROTATE_90_SCALE = new Matrix3()
  .identity()
  .rotate(Math.PI / 2)
  .multiplyScalar(Math.sin(Math.PI / 3));

export function createArrow(a: Vector3, b: Vector3) {
      const d = new Vector3().subVectors(b, a);
      const l = Math.hypot(d.x, d.y);
      const hd = d.clone().multiplyScalar(0.5 + ARROW_OFFSET / l); // halfway along edge plus offset
      d.multiplyScalar(ARROW_SIZE / l); // arrow edge
    
      let a1, a2;
      if (l > 4 * ARROW_SIZE) {
        const c = new Vector3().addVectors(a, hd);
        a1 = new Vector3().subVectors(c, d);
        a2 = c.add(d);
      } else {
        a1 = b;
        a2 = new Vector3().addVectors(b, d);
      }
    
      const a3 = d.applyMatrix3(ROTATE_90_SCALE).add(a1);
      return [a1, a2, a3].map((c) => `${c.x},${c.y}`).join(' ');
}
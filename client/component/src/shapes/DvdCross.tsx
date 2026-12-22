import { type SVGProps, useMemo } from 'react';
import { Vector3 } from 'three';
import type { HandleChangeFunction } from '../selections/utils';
import type { Size } from '@h5web/lib';
import { DvdDragHandle } from './DvdDragHandle';

interface DvdCrossProps extends SVGProps<SVGLineElement> {
  size: Size; // canvas width, height
  coords: Vector3[]; // last coordinate vector is centre handle
  isFixed?: boolean;
  onHandleChange?: HandleChangeFunction;
}

function DvdCross(props: DvdCrossProps) {
  const { size, coords, isFixed, onHandleChange, ...svgProps } = props;

  const dragHandles = useMemo(
    () =>
      coords.slice(0, 2).map((c, i) => {
        const name = `cross-drag-${i}`;
        return (
          <DvdDragHandle
            key={name}
            name={name}
            size={size}
            i={i}
            nx={c.x}
            ny={c.y}
            onHandleChange={onHandleChange}
            {...svgProps}
          />
        );
      }),
    [coords, size, onHandleChange, svgProps]
  );
  const [centre, handle, perp] = coords;

  const L = Math.max(
    ...[
      [0, 0],
      [size.width, 0],
      [0, size.height],
      [size.width, size.height],
    ].map(([x, y]) => Math.hypot(x - centre.x, y - centre.y))
  );

  const extend = (dir: Vector3) => {
    const u = dir.clone().sub(centre).normalize().multiplyScalar(L);
    return [centre.clone().sub(u), centre.clone().add(u)];
  };

  const [d0, d1] = extend(handle);
  const [p0, p1] = extend(perp);

  return (
    <>
      <line x1={d0.x} y1={d0.y} x2={d1.x} y2={d1.y} {...svgProps} />
      <line x1={p0.x} y1={p0.y} x2={p1.x} y2={p1.y} {...svgProps} />
      {!isFixed && dragHandles}
    </>
  );
}

export default DvdCross;
export type { DvdCrossProps };

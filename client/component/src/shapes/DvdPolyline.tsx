import { type SVGProps, useMemo } from 'react';
import { Vector3 } from 'three';
import type { HandleChangeFunction } from '../selections/utils';
import type { Size } from '@h5web/lib';
import { DvdDragHandle } from './DvdDragHandle';
import { createArrow } from './utils';

interface DvdPolylineProps extends SVGProps<SVGPolylineElement> {
  size: Size; // canvas width, height
  coords: Vector3[]; // last coordinate vector is centre handle
  isClosed?: boolean;
  isFixed?: boolean;
  onHandleChange?: HandleChangeFunction;
}

function DvdPolyline(props: DvdPolylineProps) {
  const {
    size,
    coords,
    isClosed = false,
    isFixed,
    onHandleChange,
    ...svgProps
  } = props;

  const points = coords.slice(0, -1); // remove centre handle

  const dragHandles = useMemo(() => {
    const handles = coords.map((c, i) => {
      const name = `${isClosed ? 'polygon' : 'polyline'}-drag-${i}`;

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
    });
    return handles;
  }, [coords, isClosed, size, onHandleChange, svgProps]);

  const pts = useMemo(
    () => points.map((c) => `${c.x},${c.y}`).join(' '),
    [points]
  );

  const arrow = useMemo(() => createArrow(coords[0], coords[1]), [coords]);

  return (
    <>
      {isClosed ? (
        <polygon points={pts} {...svgProps} />
      ) : (
        <polyline points={pts} {...svgProps} fill="none" />
      )}
      <polygon points={arrow} {...svgProps} fill={svgProps.stroke} />
      {!isFixed && dragHandles}
    </>
  );
}

export default DvdPolyline;
export type { DvdPolylineProps };

import { type SVGProps, useMemo } from 'react';
import { Vector3 } from 'three';
import type { HandleChangeFunction } from '../selections/utils';
import type { Size } from '@h5web/lib';
import { DvdDragHandle } from './DvdDragHandle';
import { createArrow } from './utils';

interface DvdCrossProps extends SVGProps<SVGLineElement> {
  size: Size; // canvas width, height
  coords: Vector3[]; // last coordinate vector is centre handle
  isFixed?: boolean;
  onHandleChange?: HandleChangeFunction;
}

function DvdCross(props: DvdCrossProps) {
    const { size, coords, isFixed, onHandleChange, ...svgProps} = props;

    const dragHandles = useMemo(
        () =>
        coords.map((c,i) => {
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
    const [a0, a1, a2, a3, centre] = coords;
    const arrow = useMemo(() => createArrow(centre, a0), [centre, a0]);

    return (
        <>
            <line x1={a0.x} y1={a0.y} x2={a2.x} y2={a2.y} {...svgProps} />
            <line x1={a1.x} y1={a1.y} x2={a3.x} y2={a3.y} {...svgProps} />
            <polygon points={arrow} fill={svgProps.stroke} fillOpacity={svgProps.fillOpacity} stroke={svgProps.stroke} />
            {!isFixed && dragHandles}
        </>
    )
}

export default DvdCross;
export type { DvdCrossProps }

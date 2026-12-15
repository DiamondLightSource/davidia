export type {
  PlotConfig,
  BatonProps,
  NDT,
  PlotBaseProps,
  PlotSelectionProps,
  PlotBatonProps,
} from './models';

export { default as AnyPlot } from './AnyPlot';
export type { AnyPlotProps, AnyPlotVisProps } from './AnyPlot';

export {
  BatonContextProvider,
  useBatonContext,
  type BatonContextValue,
} from './BatonContext';

export { default as ConnectedPlot } from './ConnectedPlot';
export type {
  ConnectedPlotProps,
  EventConfig,
  SourceConfig,
} from './ConnectedPlot';

export { default as HeatmapPlot } from './HeatmapPlot';
export type { HeatmapData, HeatmapPlotProps } from './HeatmapPlot';

export { default as ImagePlot } from './ImagePlot';
export type { ImageData, ImagePlotProps } from './ImagePlot';

export { default as LinePlot } from './LinePlot';
export type { LineData, LineParams, LinePlotProps } from './LinePlot';

export { default as VideoPlot } from './VideoPlot';
export type { VideoPlotProps } from './VideoPlot';

export {
  PlotCustomizationContextProvider,
  usePlotCustomizationContext,
} from './PlotCustomizationContext';
export type {
  PlotCustomizationContextValue,
  PlotType,
} from './PlotCustomizationContext';
export { default as PlotToolbar, AnyToolbar } from './PlotToolbar';
export type { AnyToolbarProps } from './PlotToolbar';

export { default as ScatterPlot } from './ScatterPlot';
export type { ScatterData, ScatterPlotProps } from './ScatterPlot';

export { default as SurfacePlot } from './SurfacePlot';
export type { SurfaceData, SurfacePlotProps } from './SurfacePlot';

export { default as TableDisplay } from './TableDisplay';
export type {
  TableDisplayType,
  TableDisplayParams,
  TableDisplayProps,
} from './TableDisplay';

export { InteractionModeType } from './utils';

export { default as AxialSelection } from './selections/AxialSelection';
export { default as BaseSelection } from './selections/BaseSelection';
export { default as CircularSectorialSelection } from './selections/CircularSectorialSelection';
export { default as CircularSelection } from './selections/CircularSelection';
export { default as CrossSelection } from './selections/CrossSelection';
export { default as EllipticalSelection } from './selections/EllipticalSelection';
export { default as LinearSelection } from './selections/LinearSelection';
export { default as OrientableSelection } from './selections/OrientableSelection';
export { default as PolygonalSelection } from './selections/PolygonalSelection';
export { default as RectangularSelection } from './selections/RectangularSelection';
export { SelectionType, useSelections } from './selections/utils';
export type {
  HandleChangeFunction,
  SelectionBase,
  SelectionHandler,
  SelectionsEventListener,
  SelectionsEventType,
  SelectionOptions,
} from './selections/utils';

// Re-export @h5web/lib enums and types used by some props
export { GlyphType, ScaleType } from '@h5web/lib';
export type {
  Aspect,
  AxisScaleType,
  ColorMap,
  ColorScaleType,
  Domain,
} from '@h5web/lib';

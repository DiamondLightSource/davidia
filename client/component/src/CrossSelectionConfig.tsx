import LabelledInput from './LabelledInput';
import { isNumber } from './utils';
import CrossSelection from './selections/CrossSelection';
import { AngleInput, XInput, YInput } from './SelectionConfigComponents';
import { Fragment } from 'react';
import type { SelectionHandler } from './selections/utils';

/**
 * Props for the `CrossSelectionConfig` component.
 */
interface CrossSelectionConfigProps {
  /** The cross selection to configure */
  selection: CrossSelection;
  /** Handles update of selection */
  updateSelection?: SelectionHandler;
  /** If disabled */
  disabled?: boolean;
}

/**
 * Render the configuration options for a cross selection.
 * @param {CrossSelectionConfigProps} props - The component props.
 * @returns {JSX.Element} The rendered component.
 */
function CrossSelectionConfig(props: CrossSelectionConfigProps) {
  const { selection, updateSelection, disabled } = props;

  return (
    <Fragment key="cross">
      <XInput
        key={`XInput${selection._vStart.x}`}
        selection={selection}
        updateSelection={updateSelection}
        disabled={disabled}
      />

      <YInput
        key={`YInput${selection._vStart.y}`}
        selection={selection}
        updateSelection={updateSelection}
        disabled={disabled}
      />

      <AngleInput
        key={`Angle${selection.angle}`}
        selection={selection}
        updateSelection={updateSelection}
        disabled={disabled}
      />

      <LabelledInput<number>
        key={`ArmLength${selection.armLength}`}
        label="arm length"
        input={selection.armLength}
        updateValue={(l: number) => {
          if (updateSelection) {
            const newSelection = CrossSelection.createFromSelection(selection);
            newSelection.armLength = l;
            updateSelection(newSelection);
          }
        }}
        decimalPlaces={8}
        isValid={(v) => isNumber(v)}
        disabled={disabled}
      />
    </Fragment>
  );
}

export type { CrossSelectionConfigProps };
export default CrossSelectionConfig;

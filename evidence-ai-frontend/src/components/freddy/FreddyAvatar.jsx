import { forwardRef, memo } from 'react';
import { createAvatar } from '@bible-strong/avatar-react';
import freddyCharacter from '../../assets/freddy.avatar.json';

// Validate and compile the Freddy character once at module scope.
const Freddy = createAvatar(freddyCharacter);

/**
 * Reusable client-side Freddy avatar component backed by @bible-strong/avatar-react
 * and the exact exported `freddy.avatar.json` character definition.
 */
const FreddyAvatar = forwardRef(function FreddyAvatar(
  {
    state = 'idle',
    face,
    size = 96,
    lookAt = null,
    followPointer = false,
    emphasis = false,
    paused = false,
    muted = false,
    settleAfterMs = 0,
    ariaLabel = 'Freddy AI Assistant',
    className,
    style,
    onStateChange,
  },
  ref
) {
  return (
    <Freddy
      ref={ref}
      state={state}
      face={face}
      size={size}
      lookAt={lookAt}
      followPointer={followPointer}
      emphasis={emphasis}
      paused={paused}
      muted={muted}
      settleAfterMs={settleAfterMs}
      ariaLabel={ariaLabel}
      className={className}
      style={style}
      onStateChange={onStateChange}
    />
  );
});

export default memo(FreddyAvatar);


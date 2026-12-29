import FreddyAvatar from './FreddyAvatar';

export default function FreddyChatMessage({ message }) {
  const isUser = message.role === 'user';

  if (isUser) {
    return (
      <div className="flex w-full min-w-0 justify-end">
        <div className="box-border max-w-[88%] whitespace-pre-wrap break-normal rounded-2xl rounded-br-md bg-[#ff5729] px-3.5 py-2.5 text-[13.5px] leading-[1.55] text-white shadow-sm [overflow-wrap:anywhere]">
          {message.content}
        </div>
      </div>
    );
  }

  return (
    <div className="flex w-full min-w-0 items-start gap-2.5">
      <div className="mt-0.5 flex h-7 w-7 flex-none items-center justify-center overflow-visible rounded-full border border-white/10 bg-[#181818]">
        <FreddyAvatar
          state={message.avatarState || 'idle'}
          size={24}
          settleAfterMs={1400}
          ariaLabel="Freddy"
        />
      </div>
      <div className="box-border min-w-0 max-w-[88%] whitespace-pre-wrap break-normal rounded-2xl rounded-bl-md border border-white/10 bg-[#171717] px-3.5 py-2.5 text-[13.5px] leading-[1.55] text-[#f4f0ea] [overflow-wrap:anywhere]">
        {message.content}
      </div>
    </div>
  );
}

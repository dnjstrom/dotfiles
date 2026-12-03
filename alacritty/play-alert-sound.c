// Plays a sound file as a system sound effect, so it goes to the output
// device set in System Settings > Sound > "Play sound effects through"
// rather than the default output device (which afplay uses). Used as
// Alacritty's bell command.
#include <AudioToolbox/AudioToolbox.h>
#include <dispatch/dispatch.h>
#include <stdio.h>
#include <string.h>

int main(int argc, char **argv) {
  if (argc != 2) {
    fprintf(stderr, "usage: %s <sound file>\n", argv[0]);
    return 2;
  }
  CFURLRef url = CFURLCreateFromFileSystemRepresentation(
      NULL, (const UInt8 *)argv[1], strlen(argv[1]), false);
  SystemSoundID sound;
  if (AudioServicesCreateSystemSoundID(url, &sound) != noErr) {
    fprintf(stderr, "%s: can't load %s\n", argv[0], argv[1]);
    return 1;
  }
  // Playback is asynchronous: wait for it to finish before exiting.
  dispatch_semaphore_t done = dispatch_semaphore_create(0);
  AudioServicesPlaySystemSoundWithCompletion(sound, ^{
    dispatch_semaphore_signal(done);
  });
  dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC));
  return 0;
}

// RAF remains synchronized with the display. Carry fractional frame intervals
// forward so e.g. a 144 Hz screen does not turn a 30 Hz target into 24 Hz.
export class FramePacer {
  deadline = 0;
  activeUntil = 0;
  wake(now) {
    this.activeUntil = now + 400;
    this.deadline = 0;
  }
  due(now, moving, reading, still) {
    if (moving || now < this.activeUntil) {
      this.deadline = 0;
      return true;
    }
    // Displays do not tick evenly. Without this slack a 60 Hz screen would now and then arrive
    // a hair early for a 60 fps target, be turned away, and fall to every second frame.
    if (still || now + 4 < this.deadline) return false;
    const interval = 1000 / (reading ? 30 : 60);
    const next = this.deadline + interval;
    this.deadline = next > now ? next : now + interval;
    return true;
  }
}

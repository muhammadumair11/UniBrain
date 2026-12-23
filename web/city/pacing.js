// RAF remains synchronized with the display. Carry fractional frame intervals
// forward so e.g. a 144 Hz screen does not turn a 30 Hz target into 24 Hz.
export class FramePacer {
  deadline = 0;
  activeUntil = 0;
  wake(now) {
    this.activeUntil = now + 200;
    this.deadline = 0;
  }
  due(now, moving, reading, still) {
    if (moving || now < this.activeUntil) {
      this.deadline = 0;
      return true;
    }
    if (still || now + 0.5 < this.deadline) return false;
    const interval = 1000 / (reading ? 20 : 30);
    const next = this.deadline + interval;
    this.deadline = next > now ? next : now + interval;
    return true;
  }
}

// Token bucket per key: allows `capacity` actions in a burst, refilling `perSecond` per second.
export function createLimiter(capacity, perSecond)
{
	const buckets = new Map();
	return function take(key)
	{
		const now = Date.now();
		if (buckets.size > 10000)
		{
			buckets.clear();
		}
		let bucket = buckets.get(key);
		if (!bucket)
		{
			bucket = { tokens: capacity, at: now };
			buckets.set(key, bucket);
		}
		bucket.tokens = Math.min(capacity, bucket.tokens + (now - bucket.at) / 1000 * perSecond);
		bucket.at = now;
		if (bucket.tokens < 1)
		{
			return false;
		}
		bucket.tokens -= 1;
		return true;
	};
}

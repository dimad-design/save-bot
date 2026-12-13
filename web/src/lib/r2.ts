import { GetObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";

let cachedClient: S3Client | null = null;

function getR2Client(): S3Client | null {
  const endpoint = process.env.S3_ENDPOINT_URL;
  const accessKeyId = process.env.S3_ACCESS_KEY_ID;
  const secretAccessKey = process.env.S3_SECRET_ACCESS_KEY;
  if (!endpoint || !accessKeyId || !secretAccessKey) {
    return null;
  }
  if (!cachedClient) {
    cachedClient = new S3Client({
      region: process.env.S3_REGION || "auto",
      endpoint,
      credentials: { accessKeyId, secretAccessKey },
    });
  }
  return cachedClient;
}

export async function getPresignedMediaUrl(
  storageKey: string | null | undefined,
  expiresInSeconds = 900
): Promise<string | null> {
  if (!storageKey) return null;
  const client = getR2Client();
  const bucket = process.env.S3_BUCKET_NAME || "save-bot-media";
  if (!client) return null;

  try {
    const cmd = new GetObjectCommand({ Bucket: bucket, Key: storageKey });
    return await getSignedUrl(client, cmd, { expiresIn: expiresInSeconds });
  } catch {
    return null;
  }
}

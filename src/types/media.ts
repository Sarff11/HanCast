export interface MediaInfo {
  media_type: 'file' | 'url'
  uri: string
  title: string
  duration: number | null
  mime_type: string
  file_size: number | null
  thumbnail: string | null
  episodes?: { title: string; url: string }[]
  episode_index?: number
}

export type MediaInputState = 'idle' | 'dragover' | 'input' | 'parsing' | 'ready'

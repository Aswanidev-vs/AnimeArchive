export const AVATAR_MAX_BYTES = 5 * 1024 * 1024
export const AVATAR_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/gif']

export const isAvatarType = (type: string) => AVATAR_TYPES.includes(type)

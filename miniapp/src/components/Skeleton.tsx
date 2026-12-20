import { View } from '@tarojs/components'

export function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <View>
      {Array.from({ length: lines }).map((_, index) => (
        <View key={index} className='skeleton-block' style={{ height: index === 0 ? '220px' : '120px' }} />
      ))}
    </View>
  )
}

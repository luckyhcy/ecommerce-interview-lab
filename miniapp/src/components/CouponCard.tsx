import { Text, View } from '@tarojs/components'
import { Price } from './Price'

export function CouponCard({
  name,
  threshold,
  discount,
  action,
  onClick
}: {
  name: string
  threshold: number
  discount: number
  action?: string
  onClick?: () => void
}) {
  return (
    <View className='card row' onClick={onClick}>
      <View>
        <Text className='title'>{name}</Text>
        <Text className='muted' style={{ display: 'block', marginTop: '8px' }}>
          满 ¥{(threshold / 100).toFixed(0)} 可用
        </Text>
      </View>
      <View style={{ textAlign: 'right' }}>
        <Price cents={discount} />
        {action ? <Text className='muted' style={{ display: 'block' }}>{action}</Text> : null}
      </View>
    </View>
  )
}

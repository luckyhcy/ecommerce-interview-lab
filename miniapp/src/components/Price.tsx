import { Text } from '@tarojs/components'

export function Price({ cents, large = false, market }: { cents: number; large?: boolean; market?: number }) {
  const [intPart, dec] = (cents / 100).toFixed(2).split('.')
  return (
    <Text className={large ? 'price lg' : 'price'}>
      <Text className='yen'>¥</Text>
      {intPart}
      <Text className='dec'>.{dec}</Text>
      {market && market > cents ? <Text className='market'>¥{(market / 100).toFixed(2)}</Text> : null}
    </Text>
  )
}

/** 通过密钥指纹与配置版本识别同一连接。 */
export function sameService(left, right) {
  return !!left && !!right && ['api_key_configured', 'api_key_fingerprint', 'revision']
    .every(name => left[name] === right[name]);
}

export function serviceStatus(status) {
  const account = status?.observations?.account?.state;
  const signing = status?.observations?.signing?.state;
  const accountText = ({ valid: '有效', expired: '已过期', invalid: '失效', missing: '缺失', unknown: '未知' })[account] || '未知';
  const signingText = ({ valid: '有效', invalid: '失效', missing: '缺失', unknown: '未知' })[signing] || '未知';
  return `账号：${accountText}；签名：${signingText}。${status?.local_session_ready ? '服务会话已就绪' : '服务会话未就绪'}（不是上游实时验证）。`;
}

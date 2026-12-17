"""配置辅助命令；复用同一模板及配置入口，不执行分析。"""
from .template_catalog import available_templates
from .initialization import initialize_configuration


def run_configuration_cli(arguments):
    """执行已解析的配置命令。参数: argparse结果。返回: 退出码。异常: 配置/文件/取消上交CLI。

    初始化显示实际入口与合成预期；可运行不代表适合真实设备。
    """
    if arguments.config_command=='origins':
        from .origins import configuration_origins,render_origins
        import json
        report=configuration_origins(arguments.input,fields=arguments.fields)
        print(json.dumps(report,ensure_ascii=False,indent=2) if arguments.format=='json' else render_origins(report),
              end='\n' if arguments.format=='json' else '')
        return 0
    if arguments.config_command=='convert':
        from .file_tools import convert_configuration
        path=convert_configuration(arguments.input,arguments.output)
        print('Converted: '+str(path)+'; config types and values kept, comments not kept.')
        return 0
    if arguments.config_command=='resolve':
        from .resolution import resolve_configuration
        result=resolve_configuration(arguments.input,output=arguments.output,format=arguments.format,defaults=arguments.defaults)
        if arguments.output is None:print(result,end='')
        else:print('Effective config written: '+str(result)+'; paths are fixed to the absolute places of the original inputs.')
        return 0
    if arguments.list:
        if arguments.scene is not None or arguments.output is not None:
            raise ValueError('--list cannot be used with a scenario or an output folder')
        for template in available_templates():print(template.name+' — '+template.title)
        return 0
    if arguments.scene is None or arguments.output is None:
        raise ValueError('config init needs a scenario name and a new --output folder; use --list to see the scenarios')
    path=initialize_configuration(arguments.scene,arguments.output,style=arguments.style)
    template=next(t for t in available_templates() if t.name==arguments.scene)
    print('Sample scenario created: '+str(path))
    print('Expected: '+template.expected)
    print('Before real use, check units, directions, expire times and thresholds.')
    return 0
